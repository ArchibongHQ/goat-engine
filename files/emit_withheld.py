#!/usr/bin/env python3
"""Emit a WITHHELD event + page when the gate fails (Peter's decision,
1 Dec 2026 ~18:03 WAT).

Usage:
    emit_withheld.py <run_dir> [--run-date YYYY-MM-DD]
        [--artifact report.html] [--fix-note <text>]
    emit_withheld.py <run_dir> --resolve --superseded-by <ref>
    emit_withheld.py <run_dir> --record-attempt <note>

On a gate failure (blocking FAIL or blocking PENDING in checklist.json,
i.e. the checks that stop a --final run):
  - writes withheld_<run_date>.json in the run folder (machine-readable
    event: failing checks, run id, timestamp, fix attempts, fixed flag)
  - builds withheld.html via withheld_page.py (names the failing checks,
    states a fix is underway and when the board will follow)
  - prints a chat-ready summary for the run agent to deliver
Exit 0 when an event was emitted; exit 2 when there is no gate failure
(nothing withheld); exit 1 on a real error (missing/corrupt
checklist.json with no preflight log to fall back on, missing event
file for --resolve/--record-attempt). When checklist.json is absent
but a preflight log in the run folder records FAIL checks, the event
and page are emitted from that log (preflight-only failure).

--resolve marks the event fixed (watcher use, after the gate clears and
the corrected board is delivered with a correction note superseding the
WITHHELD page). --record-attempt appends a fix-attempt note to the
event. The page is sent regardless of the fix outcome — never silently
missing.

Exit codes: 0 event emitted; 2 no gate failure (nothing withheld,
including an honest no-code board: clean verifier, every slip empty
with a named reason, only downstream booking checks PENDING, and no
other hard blocker). A clean verifier with empty slips is no-code
only when nothing else blocks the board. A red regression suite
record, a canonical board with no proven Arbiter promotion, or an
explicit hard_blockers.json record in the run folder each withhold
the board and are named as the cause. Downstream booking checks
that are only pending because no booking file exists are never
named as a cause when a real failure explains the board;
1 real error (missing/corrupt checklist.json with no verifier or
withheld record to read, missing event file for
--resolve/--record-attempt); 4 this exact WITHHELD failure is
already recorded in the delivery ledger, so the page must not be
sent again; 3 the WITHHELD page itself failed its
code-free self-check — the page is NOT sent and the failure escalates
as a withheld-event of type WITHHELD_PAGE_UNSAFE (plan §A1, C1 §8.1).

On every emit the WITHHELD page is also recorded in the delivery
ledger as kind ``notice`` (plan §A1, C1 §8.1) via delivery_ledger's
record_notice. The ledger write is best-effort: a ledger failure must
never lose the WITHHELD page or event — it is reported on stderr and
recorded in the event's ``ledger_notice`` field instead.
"""
import argparse
import hashlib
import html
import unicodedata
import json
import os
import re
import stat
import sys
import tempfile
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import delivery_ledger as dl  # noqa: E402
import board_generation  # noqa: E402
def _load_withheld_page():
    """Load the withheld_page.py beside this file, by path.

    A plain import can return a stale copy another module loaded
    from a different tree (live drift): the gate then runs old
    rules or crashes on a new signature. The sibling file is the
    version synced with this one; absence fails closed upstream.
    """
    import importlib.util
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "withheld_page.py")
    loaded = sys.modules.get("withheld_page")
    if loaded is not None and os.path.abspath(
            getattr(loaded, "__file__", "") or "") == path:
        return loaded
    try:
        spec = importlib.util.spec_from_file_location(
            "withheld_page", path)
        mod = importlib.util.module_from_spec(spec)
        # Register under the plain name: a private alias splits
        # WithheldPageUnsafeError identity, so callers catching the
        # imported class miss the sibling copy's raises.
        sys.modules["withheld_page"] = mod
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None

_withheld_page = _load_withheld_page()
if _withheld_page is None:  # sibling gate module absent: fail loud
    raise ImportError("withheld_page.py absent beside emit_withheld.py")
WithheldPageUnsafeError = _withheld_page.WithheldPageUnsafeError
build_withheld_page = _withheld_page.build_withheld_page
build_withheld_html = _withheld_page.build_withheld_html
gate_failure_items = _withheld_page.gate_failure_items


def _failing_identity(records):
    """Exact failing-record identity for withheld dedupe.

    Identifiers alone do not prove the same failure. Titles,
    rules, blocking state, status and evidence are the facts the
    page names, so a changed record under the same identifier is
    a new withheld failure and must re-emit and rebind.
    """
    identity = []
    for record in records or []:
        if not isinstance(record, dict):
            identity.append({"id": str(record)})
            continue
        identity.append({
            "id": record.get("id"),
            "title": record.get("title"),
            "rule": record.get("rule"),
            "blocking": bool(record.get("blocking")),
            "status": record.get("status"),
            "evidence": record.get("evidence"),
        })
    return sorted(identity, key=lambda item: str(item.get("id")))


def _unsafe_bound_bytes(event):
    """Canonical bytes an unsafe-page notice binds.

    The event file gains the ledger result after the notice is
    recorded, so hashing the file would bind bytes that change
    a moment later. The bound record names the stable unsafe
    facts only, with no timestamp and no ledger result, so a
    repeated unsafe emit binds the same record and deduplicates
    instead of drifting.
    """
    bound = {
        "run_date": event.get("run_date"),
        "event_type": "WITHHELD_PAGE_UNSAFE",
        "artifact": event.get("artifact"),
        "unsafe_tokens": sorted(event.get("unsafe_tokens") or []),
        "failing": _failing_identity(
            event.get("failing_checks") or []),
        "generation_id": event.get("generation_id"),
        "generation_conflict": event.get("generation_conflict"),
        "page": None,
    }
    return json.dumps(bound, sort_keys=True).encode("utf-8")


def _record_notice_best_effort(ledger_path, run_date, event_file, note,
                               chat_id="chat", source_file=None,
                               dedupe_content=None,
                               source_sha256=None,
                               source_byte_length=None):
    """Record the WITHHELD page in the ledger as kind 'notice'.

    Best-effort by design: returns "recorded", "deduplicated" (same
    permanent business ID already recorded -- Batch E2, no append), or
    "failed: <reason>". The artifact label is derived from
    ``source_file`` (the page/event actually emitted); ``dedupe_content``
    carries the stable fields (the page/event embed timestamps, so
    hashing raw bytes would defeat dedup). A ledger failure never
    blocks the WITHHELD page or event.
    """
    try:
        notice = dl.record_notice(
            ledger_path, run_date, chat_id=chat_id,
            event=os.path.basename(event_file), note=note,
            source_file=source_file or event_file,
            dedupe_content=dedupe_content,
            source_sha256=source_sha256,
            source_byte_length=source_byte_length)
        return "deduplicated" if notice.get("deduplicated") else "recorded"
    except Exception as exc:  # noqa: BLE001 - ledger must never lose a WITHHELD
        print("WARNING: could not record WITHHELD notice in ledger %s: %s"
              % (_strip_lowercase_codes(ledger_path),
                 _strip_lowercase_codes(exc)), file=sys.stderr)
        return "failed: %s" % _strip_lowercase_codes(exc)


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


def _today_wat():
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("Africa/Lagos")).strftime("%Y-%m-%d")


# Checklist names the emitter may read, in order. The final pass
# writes checklist.json for main and early boards alike, and
# early_checklist.json is the legacy early final name. The
# pre-booking variants are gate evidence only when they carry a
# real blocking failure beside the six lawful pre-booking pending
# items, and they can never resolve a withheld event.
_FINAL_CHECKLIST_NAMES = ("checklist.json", "early_checklist.json")
_PREBOOKING_CHECKLIST_NAMES = (
    "early_checklist_prebooking.json", "checklist_prebooking.json")
_PREBOOKING_PENDING_IDS = frozenset({
    "book-live", "book-buffer", "book-verify",
    "postbook-quality", "rep-deliver", "wa-deliver"})
_SLIPS_STATES = ("present", "empty", "absent", "corrupt")


def _load_checklist_named(run_dir, names):
    """First readable checklist among names, with its filename.

    Raises FileNotFoundError when none of the names exists, and
    ValueError when the first existing one is corrupt or has no
    items list, so a corrupt final checklist never falls through
    to a stale variant.
    """
    for name in names:
        path = os.path.join(run_dir, name)
        if not os.path.exists(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (ValueError, UnicodeDecodeError, OSError) as exc:
            raise ValueError(
                "checklist %s is unreadable: %s" % (path, exc))
        if isinstance(data, dict) \
                and isinstance(data.get("items"), list):
            return data, name
        raise ValueError("checklist %s has no 'items' list" % path)
    raise FileNotFoundError(
        "no checklist among %s in %s" % (", ".join(names), run_dir))


def _load_checklist(run_dir):
    """Final checklist document, early final name included."""
    return _load_checklist_named(
        run_dir, _FINAL_CHECKLIST_NAMES)[0]


def _checklist_slips_states(checklist):
    """Every recorded slips state word, fingerprint first.

    Sources are the slips fingerprint, the fingerprint, the
    checklist top level and the final gate record. A recorded
    empty or malformed word still counts, so it cannot hide a
    disagreement. Only a null or missing word is no record.
    """
    fp = checklist.get("board_fingerprint") or {}
    slips_fp = fp.get("slips") if isinstance(fp, dict) else None
    gate = checklist.get("final_gate")
    return [source["slips_state"]
            for source in (slips_fp, fp, checklist, gate)
            if isinstance(source, dict)
            and source.get("slips_state") is not None]


def _checklist_slips_state(checklist):
    """Recorded slips state word, or None for a legacy checklist.

    Disagreeing words return the first, and the fingerprint and
    absent-refusal checks refuse the disagreement by name, so no
    reader silently picks a winner.
    """
    states = _checklist_slips_states(checklist)
    return states[0] if states else None


def _slips_leg_count(doc):
    """Legs plus singles across the slips document shapes."""
    slips = doc.get("slips") if isinstance(doc, dict) else doc
    total = 0
    if isinstance(slips, list):
        for slip in slips:
            if isinstance(slip, dict):
                if isinstance(slip.get("legs"), list):
                    total += len(slip["legs"])
                if isinstance(slip.get("singles"), list):
                    total += len(slip["singles"])
    elif isinstance(doc, dict):
        for entry in doc.values():
            if isinstance(entry, dict) \
                    and isinstance(entry.get("legs"), list):
                total += len(entry["legs"])
            elif isinstance(entry, list):
                total += len(entry)
    return total


def _slips_shape_ok(doc):
    """True when a parsed document is a slips document shape.

    Mirrors the checklist writer rule: a slips list of entries
    holding legs or singles lists, a category map beside scalar
    metadata, or a bare list of slip entries. Anything else is
    corrupt, never honestly empty.
    """
    def entry_ok(entry):
        if not isinstance(entry, dict):
            return False
        seen = False
        for key in ("legs", "singles"):
            if key in entry:
                seen = True
                if not isinstance(entry[key], list) or not all(
                        isinstance(leg, (dict, str))
                        for leg in entry[key]):
                    return False
        return seen
    if isinstance(doc, list):
        return all(entry_ok(entry) for entry in doc)
    if not isinstance(doc, dict):
        return False
    if "slips" in doc:
        return isinstance(doc.get("slips"), list) and all(
            entry_ok(entry) for entry in doc["slips"])
    if not doc:
        return True
    categories = 0
    for entry in doc.values():
        if entry_ok(entry):
            categories += 1
        elif isinstance(entry, list) and all(
                isinstance(leg, (dict, str)) for leg in entry):
            categories += 1
        elif isinstance(entry, (str, int, float, bool)) \
                or entry is None:
            continue
        else:
            return False
    return categories > 0


def _booking_record_names(run_dir):
    """Every booking record filename present in the run folder.

    Main and early booking files, journals and receipts all
    count. Checklist names never count, pre-booking included.
    """
    try:
        names = os.listdir(run_dir)
    except OSError:
        return []
    return [name for name in names
            if name.endswith(".json")
            and name not in _FINAL_CHECKLIST_NAMES
            and name not in _PREBOOKING_CHECKLIST_NAMES
            and (name.startswith("booking")
                 or name.startswith("early_booking"))]


def _normalise_scan_text(text):
    """Decode entities and remove invisible format characters.

    A code split by a zero width, bidi, tag, selector or other
    format character renders as one readable token, so scan and
    strip copies remove every Unicode format character plus the
    default ignorable selectors and joiners before matching.
    """
    decoded = str(text or "")
    for _ in range(4):
        unescaped = html.unescape(decoded)
        if unescaped == decoded:
            break
        decoded = unescaped
    ignorable = (
        (0x00AD, 0x00AD), (0x034F, 0x034F), (0x061C, 0x061C),
        (0x115F, 0x1160), (0x17B4, 0x17B5), (0x180B, 0x180F),
        (0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x206F),
        (0x3164, 0x3164), (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF),
        (0xFFA0, 0xFFA0), (0xFFF0, 0xFFFB),
        (0xE0000, 0xE0FFF))
    return "".join(
        ch for ch in decoded
        if unicodedata.category(ch) != "Cf"
        and not any(lo <= ord(ch) <= hi for lo, hi in ignorable))


def _assert_page_code_free(page_html):
    """Refuse a withheld page carrying a code or slip link.

    The page builder strips uppercase code tokens. This second
    check catches lowercase code shapes and any SportyBet link
    text the builder pattern misses, before the page is written.
    The token label never carries the code itself.
    """
    found = []
    # Visible text only: style colours and markup attributes are
    # not codes a reader could use.
    text = re.sub(r"<(style|script)\b.*?</\1>", " ", page_html,
                  flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    text = _normalise_scan_text(text)
    if "sportybet" in page_html.lower():
        found.append("sportybet-link")
    if re.search(r"\b(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Za-z])"
                 r"[A-Za-z0-9]{6}\b", text):
        # Uppercase shapes were already stripped or refused by
        # the builder, so a remaining mixed token with a lower
        # case letter is the gap this check closes.
        for token in re.findall(r"\b[A-Za-z0-9]{6}\b", text):
            if re.fullmatch(r"rule\d+", token):
                continue
            if any(c.isdigit() for c in token) \
                    and any(c.islower() for c in token):
                found.append("lowercase-code")
                break
    if found:
        raise WithheldPageUnsafeError(
            "WITHHELD page carries code-like content: %s"
            % ", ".join(found), tokens=found)


def _validator_state_problem(run_dir, run_date, checklist):
    """Disagreement between validator result and checklist state."""
    path = os.path.join(
        run_dir, "validator_result_%s.json" % run_date)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return "dated validator result is unreadable"
    if not isinstance(doc, dict):
        return "dated validator result is not a record"
    if doc.get("generation_id") and checklist.get("generation_id") \
            and doc["generation_id"] != checklist["generation_id"]:
        return ("validator result generation disagrees with "
                "checklist generation")
    if doc.get("slips_state") not in _SLIPS_STATES:
        if _checklist_slips_state(checklist) is None \
                and "slips_state" not in doc:
            # Both records predate the state word: the legacy
            # hash-only rule stands, no invented disagreement.
            return None
        return ("dated validator result carries no valid "
                "slips_state word")
    state = _checklist_slips_state(checklist)
    if state is None:
        if doc["slips_state"] in ("absent", "corrupt"):
            return ("validator result slips_state %r beside a "
                    "checklist with no state word"
                    % doc["slips_state"])
        return None
    if doc["slips_state"] != state:
        return ("validator result slips_state %r disagrees with "
                "checklist slips_state %r"
                % (doc["slips_state"], state))
    return None


def _final_gate(checklist):
    """(gate record, malformed flag) for a checklist document."""
    if "final_gate" not in checklist:
        return {}, False
    gate = checklist.get("final_gate")
    if gate is None:
        return {}, True
    if not isinstance(gate, dict):
        return {}, True
    return gate, False


_CODE_WORD_ALLOWLIST = frozenset({
    "absent", "beside", "checks", "exists", "folder", "record",
    "slips", "state", "title", "board", "gate", "clean",
    "empty", "present", "corrupt", "blocked", "failing",
    "evidence", "checklist", "withheld", "validator",
    "report", "early", "main", "final", "failed",
    "errors", "passed", "result", "status", "reason",
    "oracle", "market", "closed", "during", "season", "window",
    "before", "within", "across", "behind", "around",
    "source", "method", "detail", "counts", "latest",
    "engine", "bundle", "halves", "scored", "design",
    "merged", "proven", "remain", "stands", "yields",
    "aimode", "funnel", "share", "score", "fresh",
    "priced", "corners", "under", "validate",
    "cannot", "fields", "wiring", "signed", "verdict",
    "second", "minute", "league", "player", "season"})


def _strip_lowercase_codes(text):
    """Remove lowercase code shapes from a dynamic page field.

    Booking codes are six characters and pure letter codes exist,
    so a six character token with a lowercase letter in evidence,
    a title or a fix note is treated as code-like, apart from the
    plain words the gate itself writes. The replacement is
    visible so the page stays auditable.
    """
    def replace(match):
        token = match.group(0)
        if token.lower() in _CODE_WORD_ALLOWLIST \
                or re.fullmatch(r"rule\d+", token):
            return token
        if any(c.isalpha() for c in token):
            return "[code removed]"
        return token
    # Underscore counts as a separator here because the page
    # builder renders it as a space, which would otherwise
    # expose a six character folder-name segment as a token.
    decoded = _normalise_scan_text(text)
    return re.sub(r"(?<![A-Za-z0-9])[A-Za-z0-9]{6}"
                  r"(?![A-Za-z0-9])", replace, decoded)


def _sanitise_failing(failing):
    """Copy failing items with lowercase codes stripped."""
    out = []
    for item in failing:
        if isinstance(item, dict):
            item = dict(item)
            for key in ("id", "title", "rule", "evidence"):
                if item.get(key):
                    item[key] = _strip_lowercase_codes(item[key])
        out.append(item)
    return out


def _sanitise_summary(summary):
    """Copy a checklist summary with code shapes stripped."""
    if not isinstance(summary, dict):
        return summary
    def clean(value):
        if isinstance(value, str):
            return _strip_lowercase_codes(value)
        if isinstance(value, dict):
            return {_strip_lowercase_codes(k): clean(v)
                    for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [clean(v) for v in value]
        return value
    return {_strip_lowercase_codes(k): clean(v)
            for k, v in summary.items()}


_KNOWN_CHECKLIST_IDS = None


def _known_checklist_ids():
    """Exact checklist item identifiers from the classification.

    Output: a frozenset of identifier strings, empty when the
    classification beside this module is unreadable, so the
    code-free check then fails closed with no exemption.
    """
    global _KNOWN_CHECKLIST_IDS
    if _KNOWN_CHECKLIST_IDS is None:
        try:
            path = os.path.join(
                os.path.dirname(os.path.abspath(__file__)),
                "checklist_classification.json")
            with open(path, encoding="utf-8") as handle:
                document = json.load(handle)
            _KNOWN_CHECKLIST_IDS = frozenset(
                str(item["id"]) for item in document.get("items")
                or [] if isinstance(item, dict) and item.get("id"))
        except (OSError, ValueError, TypeError, AttributeError):
            _KNOWN_CHECKLIST_IDS = frozenset()
    return _KNOWN_CHECKLIST_IDS


def _assert_dynamic_code_free(failing, summary, *texts):
    """Refuse the page when a dynamic field carries a code shape.

    Stripping evidence would change the pinned unsafe page
    contract: a code in a dynamic field escalates as
    WITHHELD_PAGE_UNSAFE with no page sent. Plain gate words and
    rule references are exempt. The run folder name is stripped
    separately because a folder segment is not a code.
    """
    found = []

    def scan(value):
        if isinstance(value, dict):
            for k, v in value.items():
                scan(k)
                scan(v)
        elif isinstance(value, (list, tuple)):
            for v in value:
                scan(v)
        elif isinstance(value, str):
            decoded = _normalise_scan_text(value)
            for token in re.findall(
                    r"(?<![A-Za-z0-9])[A-Za-z0-9]{6}"
                    r"(?![A-Za-z0-9])", decoded):
                if token.lower() in _CODE_WORD_ALLOWLIST \
                        or re.fullmatch(r"rule\d+", token):
                    continue
                if any(c.isalpha() for c in token):
                    found.append(token)

    # Evidence prose is stripped for the page instead of refused,
    # because plain six letter words are ordinary evidence. The
    # identifier fields below refuse, so a code there escalates.
    # Exact known checklist identifiers are exempt, 2 Jan 2027:
    # book-buffer and book-verify are producer written checklist
    # ids whose plain six letter segments refused the page, so
    # no withheld page was sent at all. The exemption binds the
    # exact identifier from checklist_classification.json, never
    # a word, so an unknown identifier carrying a code shape
    # still refuses. An unreadable classification exempts
    # nothing and the check fails closed as before.
    known_ids = _known_checklist_ids()
    for item in failing or []:
        if isinstance(item, dict) \
                and item.get("id") not in known_ids:
            scan(item.get("id"))
    scan(summary)
    for text in texts:
        scan(text)
    if found:
        raise WithheldPageUnsafeError(
            "WITHHELD page carries code-like content",
            tokens=sorted(set(found)))


def _page_would_be_unsafe(run_date, run_dir, artifact, failing,
                          summary, fix_note, verdict_file,
                          generation_id):
    """True when rendering this emit would refuse as unsafe.

    Inputs: the same fields the emit path renders from. Outputs:
    True only when the dynamic-field check, the page build or
    the page check raises the unsafe error. Any other render
    failure returns False, so the emit path itself surfaces it
    by name instead of the dedupe guard hiding it. This decides
    the unsafe dedupe: an earlier unsafe emit, for example one
    caused only by six-letter words in a fix note, must not
    refuse a later emit whose page renders safely, because then
    no page stands for the failure at all.
    """
    try:
        _assert_dynamic_code_free(
            failing, summary, artifact, fix_note,
            verdict_file, generation_id)
        page_html = build_withheld_html(
            run_date=run_date,
            run_dir_name=_strip_lowercase_codes(
                os.path.basename(os.path.abspath(run_dir))),
            artifact=artifact,
            failing=_sanitise_failing(failing),
            summary=summary,
            checklist_path=verdict_file,
            fix_note=fix_note,
            generation_id=generation_id)
        _assert_page_code_free(page_html)
    except WithheldPageUnsafeError:
        return True
    except Exception:  # noqa: BLE001 - emit path names it
        return False
    return False


def _fingerprint_files(checklist):
    """Verdicts and slips filenames a checklist fingerprint binds."""
    fp = checklist.get("board_fingerprint") or {}
    if not isinstance(fp, dict):
        return {}
    out = {}
    for key, out_key in (("verdicts", "verdicts_file"),
                         ("slips", "slips_file")):
        entry = fp.get(key)
        if isinstance(entry, dict) \
                and isinstance(entry.get("file"), str):
            out[out_key] = entry["file"]
    return out


def _resolve_binding_problem(event, checklist):
    """Pass and generation binding between event and checklist.

    A checklist proves only the pass its fingerprint judged.
    Early verdicts beside main slips, an early event cleared by
    main fingerprint files, a main event cleared by early
    fingerprint files, or generations that disagree all refuse.
    Events written before fingerprint binding carry no
    fingerprint_files record, so the verdict file name and the
    generation carry the binding for those.
    """
    files = _fingerprint_files(checklist)
    verdicts = files.get("verdicts_file", "")
    slips = files.get("slips_file", "")
    if verdicts and slips \
            and verdicts.startswith("early_") \
            != slips.startswith("early_"):
        return ("checklist fingerprint mixes early and main "
                "pass files")
    if "fingerprint_files" in event \
            and not isinstance(event["fingerprint_files"], dict):
        return "withheld event fingerprint binding is malformed"
    bound = event.get("fingerprint_files") or {}
    if isinstance(bound, dict) and bound:
        for key, value in bound.items():
            if key not in ("verdicts_file", "slips_file") \
                    or not isinstance(value, str):
                return ("withheld event fingerprint binding "
                        "is malformed")
        for key, value in bound.items():
            if files.get(key) != value:
                return ("checklist fingerprint %s does not match "
                        "the withheld event binding" % key)
    event_verdict = str(event.get("verdict_file") or "")
    if event_verdict.startswith("early_") and verdicts \
            and not verdicts.startswith("early_"):
        return ("early withheld event cannot clear on main "
                "pass proof")
    same_generation = bool(
        event.get("generation_id")
        and checklist.get("generation_id")
        and event["generation_id"] == checklist["generation_id"])
    if verdicts.startswith("early_") \
            and not event_verdict.startswith("early_") \
            and not same_generation:
        return ("withheld event cannot clear on early "
                "pass proof")
    if event.get("generation_id") \
            and checklist.get("generation_id") \
            and event["generation_id"] \
            != checklist["generation_id"]:
        return "checklist generation does not match the event"
    return None


def _atomic_write_json(path, obj):
    _atomic_write_bytes(path, json.dumps(obj, indent=1).encode("utf-8"))


def _atomic_write_bytes(path, data):
    """Write bytes to path through an exclusive temp plus replace.

    Opening a fixed temp name or the target name directly follows a
    planted hardlink or symlink and truncates the outside file
    (lane 4458 slice B). mkstemp creates a fresh exclusive inode in
    the target folder, so a planted link at either name is replaced
    itself or ignored, never written through. An existing target
    keeps its permission bits; a new file gets 0o644.
    """
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".atomic-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        try:
            _st = os.lstat(path)
            mode = (_st.st_mode & 0o777
                    if stat.S_ISREG(_st.st_mode) else 0o644)
        except OSError:
            mode = 0o644
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _event_path(run_dir, run_date):
    return os.path.join(run_dir, "withheld_%s.json" % run_date)


def _load_event(path):
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    if not isinstance(doc, dict):
        raise ValueError("withheld event is not a record")
    for key in ("failing_checks", "fix_attempts"):
        if key in doc and not isinstance(doc[key], list):
            raise ValueError(
                "withheld event %s is not a list" % key)
    return doc


def _fingerprint_failure(run_dir, checklist):
    """Slice 7: a checklist that cannot prove it describes the
    current verdicts/slips is itself a blocking gate failure.
    Missing fingerprint was vacuous ok: a stale all-PASS checklist
    read as no gate failure for a board it never checked.

    Slips state is judged beside the hash. Absent is truthful only
    with a null hash and no slips file on disk. Present, empty and
    corrupt each need the hash to match and the file content to
    agree with the word, so no state can borrow another state's
    proof. A legacy checklist with no state word keeps the old
    hash-only rule."""
    fp = checklist.get("board_fingerprint") or {}
    state = _checklist_slips_state(checklist)
    for key, default in (("verdicts", "verdicts.json"),
                         ("slips", "slips.json")):
        # Early checklists fingerprint early_verdicts.json /
        # early_slips.json; honour the recorded filename (basename
        # only, fail closed on any path) instead of assuming the
        # main-board names (16 Dec 2026 early withheld false FAIL).
        entry = fp.get(key) if isinstance(fp, dict) else None
        if not isinstance(entry, dict):
            entry = {}
        fname = entry.get("file") or default
        if not isinstance(fname, str) \
                or fname != os.path.basename(fname):
            return "%s fingerprint file %r is not a plain filename" \
                % (key, fname)
        want = entry.get("sha256")
        path = os.path.join(run_dir, fname)
        if key == "slips":
            states = _checklist_slips_states(checklist)
            if any(s != states[0] for s in states[1:]):
                return "slips_state records disagree in checklist"
            if state is not None and state not in _SLIPS_STATES:
                return "unknown slips_state %r in checklist" % (state,)
            if state == "absent":
                if want:
                    return ("absent slips state carries a hash in "
                            "board_fingerprint")
                if os.path.lexists(path):
                    return ("absent slips state claimed while %s "
                            "exists" % fname)
                continue
        if want is not None and not isinstance(want, str):
            return "%s hash in board_fingerprint is not text" % key
        if not want:
            return "no %s hash in board_fingerprint" % key
        if os.path.islink(path):
            real = os.path.realpath(path)
            root = os.path.realpath(run_dir)
            if os.path.commonpath([real, root]) != root:
                return ("%s is a link outside the run folder"
                        % fname)
        if not os.path.isfile(path):
            return "%s missing, checklist fingerprint unverifiable" % fname
        with open(path, "rb") as fh:
            got = hashlib.sha256(fh.read()).hexdigest()
        if got != want:
            return ("%s hash %s does not match checklist "
                    "fingerprint %s" % (fname, got[:12], want[:12]))
        if key == "slips" and state is not None:
            try:
                with open(path, encoding="utf-8") as fh:
                    doc = json.load(fh)
                shape_ok = _slips_shape_ok(doc)
            except (OSError, ValueError):
                doc, shape_ok = None, False
            if state == "corrupt":
                if shape_ok:
                    return ("corrupt slips state claimed but %s "
                            "parses as a slips document" % fname)
            elif not shape_ok:
                return ("%s slips state claimed but %s is not a "
                        "readable slips document" % (state, fname))
            elif state == "empty" and _slips_leg_count(doc):
                return ("empty slips state claimed but %s carries "
                        "legs" % fname)
            elif state == "present" and not _slips_leg_count(doc):
                return ("present slips state claimed but %s carries "
                        "no legs" % fname)
    return None


def _record_present(run_dir, names):
    """True when any named record exists with real content.

    An empty object, empty list or empty slips list is no record.
    An unreadable file counts as present, because its content
    cannot be proven empty.
    """
    for name in names:
        path = os.path.join(run_dir, name)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            return True
        if doc not in ({}, [], {"slips": []}, None):
            return True
    return False


def _absent_state_refusal(run_dir, checklist, failing):
    """Reason absent slips state must refuse emission, or None.

    Absent is accepted only beside blocking failures with codes
    absent and booking absent. Beside codes, a booking receipt, a
    clean checklist, a slips file on disk or a hash, the absent
    claim contradicts the run folder and emission refuses by
    name. Missing never means empty.
    """
    states = _checklist_slips_states(checklist)
    if "absent" not in states:
        return None
    if any(s != states[0] for s in states[1:]):
        return "slips_state records disagree in checklist"
    fp = checklist.get("board_fingerprint") or {}
    slips_fp = fp.get("slips") if isinstance(fp, dict) else None
    if not isinstance(slips_fp, dict):
        slips_fp = {}
    fname = slips_fp.get("file") or "slips.json"
    if slips_fp.get("sha256"):
        return "absent slips state carries a hash"
    if not isinstance(fname, str) \
            or fname != os.path.basename(fname):
        return ("absent slips state with a fingerprint file "
                "that is not a plain filename")
    if os.path.lexists(os.path.join(run_dir, fname)):
        return "absent slips state claimed while %s exists" % fname
    if _record_present(run_dir, ("codes.json", "early_codes.json")):
        return "absent slips state beside codes present"
    if _record_present(run_dir, _booking_record_names(run_dir)):
        return "absent slips state beside a booking receipt present"
    core = [it for it in failing
            if it.get("id") != "checklist-fingerprint"
            and not _is_booking_pending(it)
            and it.get("id") not in _PREBOOKING_PENDING_IDS]
    gate, gate_malformed = _final_gate(checklist)
    if gate.get("blocked") or gate_malformed \
            or ("summary" in checklist
                and not isinstance(
                    checklist.get("summary"), dict)) \
            or checklist.get("validator_result_write_failure"):
        core = core or [{"id": "checklist-final-gate"}]
    if not core:
        return ("absent slips state beside a clean checklist "
                "with no blocking failure")
    return None


def _preflight_failure_items(run_dir, run_date):
    """Gate failures from a preflight log, for a run that stopped
    before any checklist existed (18 Dec 2026 early pass: preflight
    refuse failed on drift, emit_withheld exited 1, no WITHHELD page
    could be produced). Returns (failing_items, log_basename), or
    None when no preflight log is present. A log with no FAIL check
    returns an empty list: no gate failure, nothing withheld."""
    for name in ("early_preflight_%s.log" % run_date,
                 "preflight_%s.log" % run_date,
                 "early_preflight.log", "preflight.log"):
        path = os.path.join(run_dir, name)
        if not os.path.isfile(path):
            continue
        # Stale evidence guard (18 Dec 2026): a withheld record was
        # generated from a preflight log written the previous
        # evening, naming drifts already fixed. An undated log
        # whose WAT date is not the run date is history, never
        # current gate evidence. Skip it and keep looking.
        # Exception, same day: the early pass runs at 22:00 WAT the
        # night before, so a log named for the run date and written
        # that evening is current evidence for tomorrow's run.
        # Older than the night before stays stale, dated or not.
        from datetime import date, timedelta
        from zoneinfo import ZoneInfo
        log_date = datetime.fromtimestamp(
            os.path.getmtime(path),
            ZoneInfo("Africa/Lagos")).date()
        try:
            run_day = date.fromisoformat(str(run_date))
        except ValueError:
            run_day = None
        dated_for_run = name.endswith("_%s.log" % run_date)
        fresh = log_date == run_day or (
            dated_for_run and run_day is not None
            and log_date == run_day - timedelta(days=1))
        if not fresh:
            continue
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
        failing, current = [], None
        for line in text.splitlines():
            m = re.match(r"\[(FAIL|PASS|WARN|SKIP)\]\s*"
                         r"(?:\(([a-z])\)\s*)?(.*)$", line)
            if m:
                current = None
                if m.group(1) == "FAIL":
                    current = {
                        "id": "preflight-" + (m.group(2) or
                                              str(len(failing) + 1)),
                        "title": m.group(3).strip() or "preflight check",
                        "rule": "blocking: preflight refuse stops the "
                                "run before acquisition",
                        "blocking": True, "status": "FAIL",
                        "evidence": ""}
                    failing.append(current)
                continue
            ev = re.match(r"\s+-\s+(.*)$", line)
            if ev and current is not None:
                current["evidence"] = (
                    current["evidence"] + "; " if current["evidence"]
                    else "") + ev.group(1).strip()
        if not failing and "PREFLIGHT: FAIL" in text:
            failing = [{"id": "preflight", "title": "preflight gate",
                        "rule": "blocking: preflight refuse stops the "
                                "run before acquisition",
                        "blocking": True, "status": "FAIL",
                        "evidence": "preflight log records FAIL with "
                                    "no per-check sections"}]
        return failing, name
    return None


def _completeness_failure_items(run_dir):
    """Gate failures from the completeness record, for a board that
    withheld before any checklist existed (22 Dec 2026: the unique
    slip fixture count was one of sixty five, the completeness
    check withheld the board, and no withheld page could be
    produced). Returns (failing_items, record_basename), or None
    when no completeness record is present. A record with no
    problems returns an empty list: nothing withheld."""
    name = "completeness_coverage_record.json"
    path = os.path.join(run_dir, name)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            record = json.load(f)
    except (OSError, ValueError):
        return None
    problems = record.get("problems") if isinstance(record, dict) \
        else None
    if not isinstance(problems, list):
        return None
    failing = [{
        "id": "completeness-coverage",
        "title": "Completeness and coverage check",
        "rule": "blocking: every acquired fixture has a verdict "
                "row and the slip legs cover more than the six "
                "fixture fault",
        "blocking": True, "status": "FAIL",
        "evidence": str(problem)} for problem in problems]
    return failing, name


def _design_checker_failure_items(run_dir):
    """Gate failures from the report design checker records.

    22 Dec 2026: the board withheld on the all fixtures page
    phone sideways overflow check, the completeness record was
    clean, and no checklist existed yet, so the withheld page
    program emitted no page and the failing check could not be
    named through the normal route. The checker records are
    gate evidence and must produce the page. Returns
    (failing_items, record_basename), or None when no checker
    record is present. A record with no failed check returns
    an empty list.
    """
    failing = []
    names = []
    for name in ("report_design_proof_check.json",
                 "report_design_proof_check_all_fixtures.json",
                 "report_design_delivered_check.json"):
        path = os.path.join(run_dir, name)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                record = json.load(f)
        except (OSError, ValueError):
            continue
        checks = record.get("checks") if isinstance(record, dict) \
            else None
        if not isinstance(checks, list):
            continue
        names.append(name)
        for check in checks:
            if isinstance(check, dict) and check.get("passed") is False:
                failing.append({
                    "id": "report-design-checker",
                    "title": "Report design checker: %s"
                             % check.get("check", "unnamed check"),
                    "rule": "blocking: the report page and the all "
                            "fixtures page must pass every named "
                            "design check before booking",
                    "blocking": True, "status": "FAIL",
                    "evidence": str(check.get("detail") or "")})
    if not names:
        return None
    return failing, names[0]


# Downstream booking checks: PENDING only because no booking file
# exists yet. On an honest no-code board (clean verifier, every slip
# empty with a named reason) there is nothing to book, so these
# PENDINGs are not a gate failure and must not withhold the board
# (23 Dec 2026 early pass for 24 Dec: 0 eligible, both early slips
# empty, emit withheld on these five PENDINGs alone).
_BOOKING_PENDING_IDS = frozenset((
    "slip-merge", "book-live", "book-buffer", "book-verify",
    "postbook-quality"))

_PASS_VERDICTS = frozenset(("PASS", "PASS_WITH_SWAPS", "PASS_LABELLED"))


def _sanitise_evidence(text):
    text = re.sub(r"\b[A-Za-z]+:[A-Za-z]+:\d+\b", "[fixture]",
                  str(text or ""))
    return re.sub(r"\b(?=[A-Z0-9]*\d)[A-Z0-9]{6}\b",
                  "[code removed]", text)


def _code_items(codes, evidence, title_prefix):
    return [{"id": str(code), "title": "%s: %s" % (title_prefix, code),
             "rule": "blocking: the verifier withheld this board; "
                     "no booking or delivery from it",
             "blocking": True, "status": "FAIL",
             "evidence": _sanitise_evidence(evidence)}
            for code in codes]


def _record_time(record, path):
    stamp = (record or {}).get("timestamp") or \
        (record or {}).get("timestamp_utc") or \
        (record or {}).get("generated_at_utc")
    if stamp:
        try:
            parsed = datetime.fromisoformat(
                str(stamp).replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.timestamp()
        except ValueError:
            pass
    return os.path.getmtime(path)


def _verifier_state(run_dir, run_date):
    """Newest verifier/self-check record for this run date.

    The verifier can withhold before any checklist exists (23 Dec
    2026 early pass: HARD_INTEGRITY_SYSTEMIC at 22:19 WAT, emit
    errored on the missing checklist and no page could be sent),
    and a later clean self-check supersedes an earlier withheld
    record in the same folder (the unprefixed verifier_result file
    the verifier's own emit writes, beside the early_ pair). The
    newest record by its own timestamp decides; records for another
    date are stale evidence and ignored. Returns None when no
    record exists, else a dict with state withheld/clean/
    unreadable, failing items, and the record basename."""
    names = ("early_engine_selfcheck_result_%s.json" % run_date,
             "engine_selfcheck_result_%s.json" % run_date,
             "early_verifier_result_%s.json" % run_date,
             "verifier_result_%s.json" % run_date)
    best = None
    for rank, name in enumerate(names):
        path = os.path.join(run_dir, name)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                record = json.load(f)
            if not isinstance(record, dict):
                raise ValueError("record is not an object")
        except (OSError, ValueError):
            candidate = (os.path.getmtime(path), -rank,
                         {"state": "unreadable", "name": name,
                          "items": _code_items(
                              ["verifier-record-unreadable"],
                              "%s is present but unreadable; the "
                              "board cannot be certified" % name,
                              "Verifier record")})
        else:
            if record.get("date") not in (None, run_date):
                continue
            candidate = (_record_time(record, path), -rank,
                         {"record": record, "name": name})
        if best is None or candidate[:2] > best[:2]:
            best = candidate
    if best is None:
        return None
    state = best[2]
    if state.get("state") == "unreadable":
        return state
    record, name = state["record"], state["name"]
    hard = record.get("hard_failures") or \
        record.get("failing_checks") or []
    if isinstance(hard, str):
        hard = [hard]
    hard = [str(code) for code in hard if str(code).strip()]
    verdict = str(record.get("verdict") or "").upper()
    if hard or verdict == "WITHHELD" or record.get("would_block"):
        return {"state": "withheld", "name": name,
                "items": _code_items(
                    hard or [verdict or "VERIFIER_WITHHELD"],
                    record.get("reason") or
                    "verifier verdict %s in %s" % (verdict, name),
                    "Verifier gate")}
    if verdict in _PASS_VERDICTS:
        return {"state": "clean", "name": name, "items": []}
    return {"state": "withheld", "name": name,
            "items": _code_items(
                ["verifier-verdict-unknown"],
                "verifier verdict %r in %s is not a pass; failing "
                "closed" % (verdict, name), "Verifier gate")}


def _withheld_event_state(run_dir, run_date):
    """Failing items from an existing withheld event, for a run
    whose verifier wrote the event but no checklist or verifier
    record survived beside it. A fixed event is not evidence."""
    name = "withheld_%s.json" % run_date
    path = os.path.join(run_dir, name)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            event = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(event, dict) or event.get("fixed") or \
            event.get("status") == "fixed":
        return None
    raw = event.get("failing_checks") or []
    if not isinstance(raw, list):
        return None
    items = []
    for entry in raw:
        if isinstance(entry, dict) \
                and isinstance(entry.get("id"), str) \
                and entry["id"]:
            items.append(entry)
        elif str(entry).strip():
            items.extend(_code_items([str(entry)],
                                     "recorded in %s" % name,
                                     "Verifier gate"))
    if not items:
        return None
    verdict_file = os.path.basename(
        str(event.get("verdict_file") or name))
    return {"state": "withheld", "name": verdict_file, "items": items}


def _no_code_slips(run_dir):
    """(True, summary) when the newest slips file proves an honest
    no-code board: at least one slip, every slip empty, every empty
    slip carrying its named reason. (False, None) when a slip has
    legs; (None, None) when emptiness cannot be proven. Never
    inferred from a missing file."""
    candidates = [os.path.join(run_dir, name)
                  for name in ("early_slips.json", "slips.json")]
    candidates = [path for path in candidates if os.path.isfile(path)]
    if not candidates:
        return None, None
    path = max(candidates, key=os.path.getmtime)
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return None, None
    slips = doc.get("slips") if isinstance(doc, dict) else doc
    if not isinstance(slips, list) or not slips:
        return None, None
    summary = []
    for slip in slips:
        if not isinstance(slip, dict):
            return None, None
        legs = slip.get("legs")
        singles = slip.get("singles")
        if legs or singles:
            return False, None
        if singles is not None \
                and not isinstance(singles, list):
            return None, None
        if not isinstance(legs, list) or \
                not str(slip.get("empty_reason") or "").strip():
            return None, None
        summary.append("%s: %s" % (slip.get("name") or "slip",
                                   slip["empty_reason"]))
    return True, "; ".join(summary)


def _only_booking_pending(failing):
    return bool(failing) and all(
        it.get("id") in _BOOKING_PENDING_IDS and
        it.get("status") == "PENDING" for it in failing)


def _is_booking_pending(item):
    return item.get("id") in _BOOKING_PENDING_IDS and \
        item.get("status") == "PENDING"


def _blocker(item_id, title, evidence, source):
    return {"id": item_id, "title": title,
            "rule": "blocking: this hard blocker withholds the "
                    "board; no booking or delivery from it",
            "blocking": True, "status": "FAIL",
            "evidence": _sanitise_evidence(evidence),
            "_source": source}


def _suite_evidence(run_dir, run_date):
    """Newest regression suite evidence in the run folder.

    Sources, newest wins: suite_result.json, the recorded result
    acceptance.py writes, and the suite logs the pipeline leaves
    beside the board (early_suite.log, suite.log, full_suite.log).
    Newest wins because a green suite_result.json copied into the
    run folder at sync time must not mask a red suite log written
    that night (24 Dec 2026 early pass: green record from midday,
    red log with 27 failures and 73 errors that night). Evidence
    older than the night before the run date is stale history, the
    same guard the preflight log uses, and is ignored. A present
    but unreadable or unfinished record is unknown, never green.
    Returns (state, evidence, source) with state pass, fail or
    unknown, or None when no current suite evidence exists."""
    from datetime import date, timedelta
    from zoneinfo import ZoneInfo
    try:
        window_start = datetime.combine(
            date.fromisoformat(str(run_date)) - timedelta(days=1),
            datetime.min.time(),
            tzinfo=ZoneInfo("Africa/Lagos")).timestamp()
    except ValueError:
        window_start = 0
    candidates = []
    name = "suite_result.json"
    path = os.path.join(run_dir, name)
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as f:
                record = json.load(f)
            if not isinstance(record, dict):
                raise ValueError("record is not an object")
        except (OSError, ValueError):
            candidates.append((os.path.getmtime(path), "unknown",
                               "%s is present but unreadable, so the "
                               "suite result cannot be certified"
                               % name, name))
        else:
            stamp = _record_time(
                {"timestamp": record.get("recorded_at_utc")}, path)
            status = str(record.get("status") or "").upper()
            detail = record.get("result_line") or record.get("cause") \
                or "exit code %s" % record.get("exit_code")
            detail = str(detail).replace("FAILED", "failed")
            if status == "FAIL":
                state = "fail"
            elif status == "PASS":
                state = "pass"
            else:
                state = "unknown"
            candidates.append((stamp, state,
                               "%s records suite status %s: %s"
                               % (name, status or "missing", detail),
                               name))
    for name in ("early_suite.log", "suite.log", "full_suite.log"):
        path = os.path.join(run_dir, name)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "rb") as f:
                f.seek(0, os.SEEK_END)
                f.seek(max(0, f.tell() - 262144))
                text = f.read().decode("utf-8", "replace")
        except OSError:
            candidates.append((os.path.getmtime(path), "unknown",
                               "%s is present but unreadable, so the "
                               "suite result cannot be certified"
                               % name, name))
            continue
        verdicts = [(m.start(), m.group(1))
                    for m in re.finditer(
                        r"^(FAILED \([^)]*\)|OK(?: \([^)]*\))?)\s*$",
                        text, re.M)]
        ran = re.findall(r"^Ran \d+ tests.*$", text, re.M)
        if not verdicts:
            candidates.append((os.path.getmtime(path), "unknown",
                               "%s has no finished suite verdict "
                               "line, so the suite result cannot be "
                               "certified" % name, name))
            continue
        line = verdicts[-1][1]
        state = "fail" if line.startswith("FAILED") else "pass"
        candidates.append((os.path.getmtime(path), state,
                           "%s records %s%s"
                           % (name, line.replace("FAILED", "failed"),
                              ("; " + ran[-1]) if ran else ""),
                           name))
    current = [c for c in candidates if c[0] >= window_start]
    if not current:
        return None
    _stamp, state, evidence, source = max(current)
    return state, evidence, source


def _arbiter_blocker(run_dir, early):
    """Blocker when the canonical board has no proven Arbiter
    promotion for this pass, else None.

    Promotion is proven only by arbiter_promoted true on the
    canonical verdicts file (early_verdicts.json or verdicts.json)
    together with a readable Arbiter record showing no producer
    faults. Sidecar files alone never count as the board. A board
    that claims promotion with the record missing or corrupt is
    unknown and fails closed (23 Dec 2026: Arbiter artefacts were
    absent for the 24 Dec early board, yet the outcome read as
    no-code from the clean verifier and empty slips alone)."""
    prefix = "early_" if early else ""
    verdicts_name = prefix + "verdicts.json"
    record_name = prefix + "arbiter_record.json"
    pass_name = "early" if early else "main"
    verdicts_path = os.path.join(run_dir, verdicts_name)
    if not os.path.isfile(verdicts_path):
        return _blocker(
            "arbiter-promotion-missing",
            "Arbiter promotion missing for the %s board" % pass_name,
            "%s is missing, so Arbiter promotion of the %s board "
            "cannot be proven; sidecar files alone never count as "
            "the board" % (verdicts_name, pass_name), verdicts_name)
    try:
        with open(verdicts_path, encoding="utf-8") as f:
            board = json.load(f)
    except (OSError, ValueError):
        return _blocker(
            "arbiter-promotion-unproven",
            "Arbiter promotion unproven for the %s board" % pass_name,
            "%s is present but unreadable, so Arbiter promotion "
            "cannot be certified" % verdicts_name, verdicts_name)
    if not isinstance(board, dict) or \
            board.get("arbiter_promoted") is not True:
        return _blocker(
            "arbiter-promotion-missing",
            "Arbiter promotion missing for the %s board" % pass_name,
            "%s does not carry arbiter_promoted true and no proven "
            "Arbiter promotion stands for the %s board; the "
            "pre-Arbiter pool must never ship as the board"
            % (verdicts_name, pass_name), verdicts_name)
    record_path = os.path.join(run_dir, record_name)
    if not os.path.isfile(record_path):
        return _blocker(
            "arbiter-promotion-unproven",
            "Arbiter promotion unproven for the %s board" % pass_name,
            "%s claims arbiter_promoted true but %s is missing, so "
            "the promotion cannot be certified; failing closed"
            % (verdicts_name, record_name), record_name)
    try:
        with open(record_path, encoding="utf-8") as f:
            record = json.load(f)
        if not isinstance(record, dict):
            raise ValueError("record is not an object")
    except (OSError, ValueError):
        return _blocker(
            "arbiter-promotion-unproven",
            "Arbiter promotion unproven for the %s board" % pass_name,
            "%s claims arbiter_promoted true but %s is unreadable, "
            "so the promotion cannot be certified; failing closed"
            % (verdicts_name, record_name), record_name)
    faults = (record.get("summary") or {}).get("producer_faults")
    if record.get("canonical_promoted") is False or \
            (isinstance(faults, int) and faults > 0):
        return _blocker(
            "arbiter-promotion-unproven",
            "Arbiter promotion unproven for the %s board" % pass_name,
            "%s records producer faults %s or no canonical "
            "promotion, so the %s board cannot be certified"
            % (record_name, faults, pass_name), record_name)
    return None


def _explicit_blockers(run_dir):
    """Blockers from an explicit hard_blockers.json record, the
    named place a run records a hard blocker that has no gate
    record of its own. Absent means none. Present but unreadable
    or the wrong shape fails closed."""
    name = "hard_blockers.json"
    path = os.path.join(run_dir, name)
    if not os.path.isfile(path):
        return []
    try:
        with open(path, encoding="utf-8") as f:
            record = json.load(f)
        entries = record.get("blockers") if isinstance(record, dict) \
            else record
        if not isinstance(entries, list):
            raise ValueError("no blockers list")
    except (OSError, ValueError):
        return [_blocker(
            "hard-blocker-record-unreadable",
            "Hard blocker record unreadable",
            "%s is present but unreadable, so the board cannot be "
            "certified clear of hard blockers" % name, name)]
    blockers = []
    for entry in entries:
        if isinstance(entry, dict):
            blockers.append(_blocker(
                str(entry.get("id") or "hard-blocker"),
                str(entry.get("title") or "Hard blocker"),
                str(entry.get("evidence") or
                    "recorded in %s" % name), name))
        elif str(entry).strip():
            blockers.append(_blocker(
                "hard-blocker", "Hard blocker: %s" % entry,
                "recorded in %s" % name, name))
    return blockers


def _hard_blockers(run_dir, run_date, early):
    """Every hard blocker that stops a clean verifier with empty
    slips from reading as an honest no-code board: a red or
    unknown suite record, missing or unproven Arbiter promotion
    for this pass, and any explicit blocker record."""
    blockers = []
    suite = _suite_evidence(run_dir, run_date)
    if suite is not None and suite[0] != "pass":
        state, evidence, source = suite
        blockers.append(_blocker(
            "suite-red" if state == "fail" else "suite-result-unknown",
            "Regression suite is red" if state == "fail"
            else "Regression suite result unknown",
            evidence, source))
    arbiter = _arbiter_blocker(run_dir, early)
    if arbiter is not None:
        blockers.append(arbiter)
    blockers.extend(_explicit_blockers(run_dir))
    return blockers


def _slips_early(run_dir, verifier_name=None):
    """True when this board is the early pass, from the newest
    slips file, falling back to the verifier record name."""
    candidates = [name for name in ("early_slips.json", "slips.json")
                  if os.path.isfile(os.path.join(run_dir, name))]
    if candidates:
        newest = max(candidates, key=lambda name: os.path.getmtime(
            os.path.join(run_dir, name)))
        return newest.startswith("early_")
    return str(verifier_name or "").startswith("early_")


def _print_no_code(run_date, verifier_name, summary):
    print("NO-CODE: %s board: the verifier passed (%s) and every "
          "slip is honestly empty, so there is no code to book and "
          "nothing is withheld. %s"
          % (run_date, _strip_lowercase_codes(verifier_name),
             _strip_lowercase_codes(summary)))


def _generation_state(run_dir, run_date, verdict_file=None):
    """Resolve board generation for a withheld event.

    Returns (generation_id, generation_conflict). A conflict is
    recorded on the event instead of choosing one side, because
    the withheld page must still be emitted naming the failure.
    """
    early = _slips_early(run_dir, verdict_file)
    prefix = "early_" if early else ""
    names = (
        prefix + "verdicts.json", prefix + "slips.json",
        prefix + "arbiter_record.json", "checklist.json",
        verdict_file or "checklist.json",
        "release_gate.json", "suite_result.json",
        prefix + "engine_selfcheck_result_%s.json" % run_date,
        prefix + "verifier_result_%s.json" % run_date)
    try:
        return board_generation.resolve_from_files(
            run_dir, names, early=early), None
    except board_generation.GenerationConflict as exc:
        return None, str(exc)


def _load_gate_checklist(run_dir):
    """Checklist the emitter may judge, with its filename.

    The final checklist wins whenever it exists. A pre-booking
    variant is used only when no final checklist exists and it
    carries a real blocking failure beside the six lawful
    pre-booking pending items. A clean pre-booking record is not
    gate evidence for emission, so FileNotFoundError sends the
    caller to its verifier and preflight paths instead.
    """
    try:
        return _load_checklist_named(run_dir, _FINAL_CHECKLIST_NAMES)
    except FileNotFoundError:
        if _record_present(
                run_dir, ("codes.json", "early_codes.json")) \
                or _record_present(
                    run_dir, _booking_record_names(run_dir)):
            # Codes or booking records mean the board moved past
            # the pre-booking pass. Its failure is stale evidence
            # and must not emit beside a booked board.
            raise FileNotFoundError(
                "pre-booking checklist is stale beside codes or "
                "booking records")
        checklist, name = _load_checklist_named(
            run_dir, _PREBOOKING_CHECKLIST_NAMES)
        failing = gate_failure_items(checklist.get("items", []),
                                     checklist=checklist)
        core = [it for it in failing
                if it.get("id") not in _PREBOOKING_PENDING_IDS
                and not _is_booking_pending(it)]
        gate, gate_malformed = _final_gate(checklist)
        if gate.get("blocked") or gate_malformed \
                or checklist.get("validator_result_write_failure") \
                or ("summary" in checklist
                    and not isinstance(
                        checklist.get("summary"), dict)) \
                or _checklist_slips_state(checklist) in (
                    "corrupt", "absent"):
            return checklist, name
        if not core:
            raise FileNotFoundError(
                "pre-booking checklist %s carries no blocking "
                "failure beside its lawful pending items" % name)
        return checklist, name


def _cmd_emit_gate(run_dir, run_date, artifact, fix_note,
                   ledger_path=None, chat_id="chat"):
    verdict_file = "checklist.json"
    checklist_summary = None
    verifier = None
    try:
        checklist, verdict_file = _load_gate_checklist(run_dir)
    except FileNotFoundError:
        # No checklist yet: the verifier/withheld record is the
        # gate evidence. A withheld record emits the page naming
        # the hard failure; a clean record with honestly empty
        # slips is a no-code outcome, never an error and never a
        # withheld page; a clean record whose slips carry legs (or
        # cannot be proven empty) fails closed, because a bookable
        # board without a checklist cannot be certified here.
        verifier = _verifier_state(run_dir, run_date)
        if verifier is not None and verifier["state"] != "clean":
            failing = verifier["items"]
            verdict_file = verifier["name"]
            preflight = None
        elif verifier is not None:
            other = [source for source in (
                _completeness_failure_items(run_dir),
                _design_checker_failure_items(run_dir))
                if source is not None and source[0]]
            if other:
                failing = []
                verdict_file = other[0][1]
                for items, name in other:
                    failing.extend(items)
                preflight = None
            else:
                no_code, _summary = _no_code_slips(run_dir)
                if no_code:
                    # Honestly empty slips under a clean verifier
                    # read as no-code only if no hard blocker
                    # stands. The shared check below decides, so a
                    # red suite or missing Arbiter promotion still
                    # emits a withheld page naming that cause.
                    failing = []
                    verdict_file = verifier["name"]
                    preflight = None
                else:
                    print("ERROR: no checklist.json in %s and the "
                          "clean verifier record %s does not prove "
                          "an empty no-code board; cannot certify "
                          "what shipped"
                          % (_strip_lowercase_codes(run_dir),
                             _strip_lowercase_codes(verifier["name"])),
                          file=sys.stderr)
                    return 1
        elif (event_state := _withheld_event_state(
                run_dir, run_date)) is not None:
            failing = event_state["items"]
            verdict_file = event_state["name"]
            preflight = None
        else:
            preflight = _preflight_failure_items(run_dir, run_date)
        if verdict_file != "checklist.json":
            pass
        elif preflight is not None and preflight[0]:
            failing, verdict_file = preflight
        else:
            # A clean completeness record must not hide a design
            # checker failure, and a clean design record must not
            # hide a completeness failure. Both are gate evidence
            # before any checklist exists.
            sources = [source for source in (
                _completeness_failure_items(run_dir),
                _design_checker_failure_items(run_dir))
                if source is not None]
            if not sources and preflight is None:
                print("ERROR: no checklist.json in %s; cannot tell "
                      "what failed" % _strip_lowercase_codes(run_dir),
                      file=sys.stderr)
                return 1
            failing = []
            verdict_file = "completeness_coverage_record.json"
            for items, name in sources:
                if items and not failing:
                    verdict_file = name
                failing.extend(items)
            if not failing and preflight is not None:
                failing, verdict_file = preflight
    except ValueError as exc:
        print("ERROR: %s" % _strip_lowercase_codes(exc), file=sys.stderr)
        return 1
    else:
        checklist_summary = checklist.get("summary")
        failing = gate_failure_items(checklist.get("items", []),
                                     checklist=checklist)
        if verdict_file in _PREBOOKING_CHECKLIST_NAMES:
            # The six lawful pre-booking pending items are never
            # named as the cause. Only the real failure emits.
            failing = [it for it in failing
                       if it.get("id")
                       not in _PREBOOKING_PENDING_IDS]
        refusal = _absent_state_refusal(run_dir, checklist, failing)
        if refusal:
            print("ERROR: emission refused, %s" % _strip_lowercase_codes(refusal),
                  file=sys.stderr)
            # Internal sentinel: cmd_emit maps this to exit 1
            # without trying the explicit blocker fallback, so a
            # hard blockers record can never defeat the refusal.
            return 5
        gate, gate_malformed = _final_gate(checklist)
        summary_malformed = "summary" in checklist \
            and not isinstance(checklist_summary, dict)
        if summary_malformed:
            checklist_summary = None
        if gate.get("blocked") or gate_malformed \
                or summary_malformed \
                or checklist.get("validator_result_write_failure"):
            failing = failing + [{
                "id": "checklist-final-gate",
                "title": "Checklist final gate blocked",
                "rule": "blocking: a checklist that records its "
                        "own block withholds, never passes",
                "blocking": True, "status": "FAIL",
                "evidence": str(
                    checklist.get(
                        "validator_result_write_failure")
                    or ("final_gate record is malformed"
                        if gate_malformed else
                        "summary record is malformed"
                        if summary_malformed else
                        "final_gate.blocked is true"))}]
        if _checklist_slips_state(checklist) == "corrupt":
            failing = failing + [{
                "id": "slips-state-corrupt",
                "title": "Slips file is corrupt",
                "rule": "blocking: corrupt slips withhold, "
                        "never pass as empty",
                "blocking": True, "status": "FAIL",
                "evidence": "slips_state is corrupt"}]
        validator_problem = _validator_state_problem(
            run_dir, run_date, checklist)
        if validator_problem:
            failing = failing + [{
                "id": "validator-state-disagreement",
                "title": "Validator result state agrees",
                "rule": "blocking: state records must agree",
                "blocking": True, "status": "FAIL",
                "evidence": validator_problem}]
        fp_problem = _fingerprint_failure(run_dir, checklist)
        if fp_problem:
            failing = [{"id": "checklist-fingerprint",
                        "title": "Checklist fingerprint matches this board",
                        "rule": "blocking: a stale or unfingerprinted "
                                "checklist withholds, never passes",
                        "blocking": True, "status": "FAIL",
                        "evidence": fp_problem}] + failing
    if verdict_file in _FINAL_CHECKLIST_NAMES:
        design = _design_checker_failure_items(run_dir)
        if design is not None:
            failing = failing + design[0]
        # Checklist present: reconcile it with the newest verifier
        # record. A withheld verifier record is the root cause and
        # replaces downstream booking PENDINGs (or a clean
        # checklist that contradicts it); any real FAIL or other
        # PENDING keeps the checklist outcome, fail closed. The
        # clean-verifier empty-slips outcome is decided below.
        verifier = _verifier_state(run_dir, run_date)
        if verifier is not None and verifier["state"] != "clean" \
                and (not failing or _only_booking_pending(failing)):
            failing = verifier["items"]
            verdict_file = verifier["name"]
    # Clean verifier plus honestly empty slips is an honest no-code
    # board only when no other hard blocker stands. A red suite
    # record, missing or unproven Arbiter promotion for this pass,
    # or an explicit blocker record withholds the board and is
    # named as the cause. Booking checks pending only because no
    # booking file exists are downstream of every real cause, so
    # they are dropped whenever a real cause is named and never
    # stand as the cause beside one (24 Dec 2026 early pass: the
    # sent page named five booking PENDINGs while the suite was
    # red and Arbiter artefacts were absent).
    if verifier is not None and verifier["state"] == "clean":
        no_code, summary = _no_code_slips(run_dir)
        if no_code:
            blockers = _hard_blockers(
                run_dir, run_date,
                _slips_early(run_dir, verifier["name"]))
            core = [it for it in failing
                    if not _is_booking_pending(it)]
            if blockers:
                known = {it.get("id") for it in core}
                failing = core + [b for b in blockers
                                  if b["id"] not in known]
                if not core:
                    verdict_file = blockers[0]["_source"]
            elif not core:
                _print_no_code(run_date, verifier["name"], summary)
                return 2
            else:
                failing = core
    # Explicit hard blockers always emit, on every board shape.
    # Before 25 Dec 2026 they were consulted only on the clean
    # verifier empty slips path, so a non-empty board withheld on
    # a pending owner ruling beside a clean checklist and a stale
    # passed release gate produced no machine readable withheld
    # event and the morning watcher had nothing to read.
    explicit = _explicit_blockers(run_dir)
    if explicit:
        known = {it.get("id") for it in failing}
        failing = failing + [b for b in explicit
                             if b.get("id") not in known]
    if any(not _is_booking_pending(it) for it in failing):
        failing = [it for it in failing
                   if not _is_booking_pending(it)]
    if not failing:
        print("no gate failure in %s; nothing withheld"
          % _strip_lowercase_codes(run_dir))
        return 2
    generation_id, generation_conflict = _generation_state(
        run_dir, run_date, verdict_file)
    event_file = _event_path(run_dir, run_date)
    attempts = []
    previously_fixed = False
    old_failing_ids = None
    old_page_sha256 = None
    old_event_type = None
    old_generation_id = None
    old_generation_conflict = None
    old_artifact = None
    old_failing_identity = None
    if os.path.exists(event_file):
        try:
            old = _load_event(event_file)
            attempts = old.get("fix_attempts", []) or []
            previously_fixed = old.get("status") == "fixed" or \
                bool(old.get("fixed"))
            old_failing_ids = sorted(
                str(it.get("id")) if isinstance(it, dict) else str(it)
                for it in old.get("failing_checks") or [])
            old_page_sha256 = old.get("page_sha256")
            old_event_type = old.get("event_type")
            old_generation_id = old.get("generation_id")
            old_generation_conflict = old.get("generation_conflict")
            old_artifact = old.get("artifact")
            old_failing_identity = _failing_identity(
                old.get("failing_checks") or [])
        except (ValueError, OSError):
            attempts = []
    # Duplicate guard, fail closed: the same failing set with the
    # page already rendered is already emitted. Re-emitting must
    # not invite a second send or a second ledger notice, even
    # when the ledger write itself failed last time. A changed
    # failing set, a fixed event, or a missing page re-emits.
    # Lane 131: already emitted only while the page on disk is
    # still the exact bytes the event and ledger notice bound.
    # A page edited after emit re-emits and rebinds, so no
    # receipt is ever declared against stale bytes. An older
    # event with no page hash cannot prove the binding, so it
    # re-emits once and gains one.
    _page_path = os.path.join(run_dir, "withheld.html")
    _page_bound = False
    if old_page_sha256 and os.path.isfile(_page_path):
        try:
            with open(_page_path, "rb") as _fh:
                _page_bound = hashlib.sha256(
                    _fh.read()).hexdigest() == old_page_sha256
        except OSError:
            _page_bound = False
    if not previously_fixed and old_failing_ids is not None and \
            old_failing_ids == sorted(str(it.get("id"))
                                      for it in failing) and \
            _page_bound and \
            old_generation_id == generation_id and \
            old_generation_conflict == generation_conflict and \
            old_artifact == artifact and \
            old_failing_identity == _failing_identity(failing):
        print("ALREADY EMITTED: %s board: this exact WITHHELD "
              "failure already has its event and page; do not send "
              "the page again. Event: %s"
              % (run_date, os.path.basename(event_file)),
              file=sys.stderr)
        return 4
    if not previously_fixed \
            and old_event_type == "WITHHELD_PAGE_UNSAFE" \
            and old_failing_ids is not None and \
            old_failing_ids == sorted(str(it.get("id"))
                                      for it in failing) and \
            old_generation_id == generation_id and \
            old_generation_conflict == generation_conflict and \
            old_artifact == artifact and \
            old_failing_identity == _failing_identity(failing) and \
            _page_would_be_unsafe(
                run_date, run_dir, artifact, failing,
                checklist_summary, fix_note, verdict_file,
                generation_id):
        # Lane 131: a repeated unsafe emit is already emitted.
        # The unsafe check above is part of the identity: when
        # this emit would render safely, for example after a fix
        # note whose six-letter words caused the unsafe emit is
        # dropped, it must produce the page instead of being
        # refused here with no page standing.
        # Rewriting the event beside a deduplicated notice would
        # drift the bound record, so nothing is rewritten. Any
        # stale page at the standard path is removed, because
        # an unsafe page must leave no sendable page behind.
        try:
            os.remove(_page_path)
        except OSError:
            pass
        print("ALREADY EMITTED: %s board: this exact unsafe "
              "WITHHELD failure already stands; no page was sent "
              "and no page stands to send. Event: %s"
              % (run_date, os.path.basename(event_file)),
              file=sys.stderr)
        return 4
    if previously_fixed:
        attempts.append({"at_utc": _now_iso(),
                         "note": "gate failed again after a fix; "
                                 "WITHHELD re-issued"})
    event = {
        "run_date": run_date,
        "run_id": os.path.basename(os.path.abspath(run_dir)),
        "generated_at_utc": _now_iso(),
        "status": "withheld",
        "event_type": "WITHHELD",
        # C1 §8.2 step 1: the event carries the verdict file path. Today
        # the gate's verdict file is the run checklist (checklist.json);
        # after the C1 merge this becomes engine_selfcheck_result_<date>.json.
        "verdict_file": verdict_file,
        "artifact": artifact,
        "failing_checks": [
            {"id": it.get("id"), "title": it.get("title"),
             "rule": it.get("rule"), "blocking": bool(it.get("blocking")),
             "status": it.get("status"), "evidence": it.get("evidence")}
            for it in failing],
        "checklist_summary": checklist_summary,
        "generation_id": generation_id,
        "generation_conflict": generation_conflict,
        "fingerprint_files": _fingerprint_files(
            locals().get("checklist") or {}),
        "fix_attempts": attempts,
        "fixed": False,
        "fixed_at_utc": None,
        "superseded_by": None,
        "ledger_notice": None,
    }
    _atomic_write_json(event_file, event)
    try:
        # Render from the failing list gathered above, so design
        # checker failures are named on the page even when a clean
        # checklist also exists. Re-reading the checklist alone
        # would drop those checks from the page.
        page_path = os.path.join(run_dir, "withheld.html")
        # Render before opening the file: an unsafe page must
        # leave no withheld.html behind for a later send to pick up.
        _assert_dynamic_code_free(
            failing, checklist_summary, artifact, fix_note,
            verdict_file, generation_id)
        page_html = build_withheld_html(
            run_date=run_date,
            run_dir_name=_strip_lowercase_codes(
                os.path.basename(os.path.abspath(run_dir))),
            artifact=artifact,
            failing=_sanitise_failing(failing),
            summary=checklist_summary,
            checklist_path=verdict_file,
            fix_note=fix_note,
            generation_id=generation_id)
        _assert_page_code_free(page_html)
        page_bytes = page_html.encode("utf-8")
        _atomic_write_bytes(page_path, page_bytes)
        # Lane 131: the event binds the exact page bytes, the
        # ledger notice binds the same bytes as its source hash,
        # and a withheld receipt binds them as its text hash.
        # One hash, three records, current bytes only.
        event["page"] = "withheld.html"
        event["page_sha256"] = hashlib.sha256(
            page_bytes).hexdigest()
        event["page_byte_length"] = len(page_bytes)
        n_named = len(failing)
    except WithheldPageUnsafeError as exc:
        # Plan §A1 / C1 §8.1: the page is NOT sent; the failure escalates
        # as a withheld-event of type WITHHELD_PAGE_UNSAFE. The event
        # file (already written above) is updated in place so the
        # watcher still has a trigger, and the escalation is recorded in
        # the ledger as a notice — the page itself never goes out.
        event["event_type"] = "WITHHELD_PAGE_UNSAFE"
        event["unsafe_tokens"] = exc.tokens
        event["page"] = None
        event["page_sha256"] = None
        event["page_byte_length"] = None
        # Lane 131: an earlier safe page at the standard path is
        # stale the moment this emit is unsafe. Remove it, so no
        # later send can pick up a page the event disowns.
        try:
            os.remove(page_path)
            event["stale_page_removed"] = True
        except FileNotFoundError:
            event["stale_page_removed"] = False
        except OSError:
            event["stale_page_removed"] = False
        bound = _unsafe_bound_bytes(event)
        event["bound_sha256"] = hashlib.sha256(bound).hexdigest()
        event["bound_byte_length"] = len(bound)
        event["ledger_notice"] = _record_notice_best_effort(
            ledger_path or dl.DEFAULT_LEDGER_PATH, run_date, event_file,
            "WITHHELD_PAGE_UNSAFE: page NOT sent (code-like tokens: %s)"
            % "code-like", chat_id=chat_id,
            source_file=event_file,
            source_sha256=event["bound_sha256"],
            source_byte_length=event["bound_byte_length"],
            dedupe_content={"event_type": "WITHHELD_PAGE_UNSAFE",
                            "artifact": artifact,
                            "tokens": ["code-like"],
                            "generation_id": generation_id,
                            "generation_conflict": generation_conflict,
                            "failing": _failing_identity(failing),
                            "bound_sha256": event["bound_sha256"]})
        _atomic_write_json(event_file, event)
        print("ESCALATION: WITHHELD_PAGE_UNSAFE. The WITHHELD page for "
              "%s failed its code-free self-check (tokens: %s) and was "
              "NOT sent. Event %s updated; fix the checklist evidence "
              "that carried a code and re-emit."
              % (run_date, "code-like",
                 os.path.basename(event_file)), file=sys.stderr)
        return 3
    except (FileNotFoundError, ValueError, OSError) as exc:
        print("ERROR: could not build withheld page: %s"
              % _strip_lowercase_codes(exc),
              file=sys.stderr)
        return 1
    event["ledger_notice"] = _record_notice_best_effort(
        ledger_path or dl.DEFAULT_LEDGER_PATH, run_date, event_file,
        "WITHHELD page emitted for delivery (chat + Telegram when "
        "wired)", chat_id=chat_id, source_file=page_path,
        dedupe_content={"event_type": "WITHHELD", "artifact": artifact,
                        "generation_id": generation_id,
                        "generation_conflict": generation_conflict,
                        "failing": _failing_identity(failing),
                        "page_sha256": event.get("page_sha256")})
    _atomic_write_json(event_file, event)
    if event["ledger_notice"] == "deduplicated":
        print("ALREADY EMITTED: %s board: this exact WITHHELD "
              "failure is already recorded in the delivery ledger; "
              "do not send the page again. Event: %s"
              % (run_date, os.path.basename(event_file)),
              file=sys.stderr)
        return 4
    print("WITHHELD: %s board, %d failing check%s"
          % (run_date, len(failing), "" if len(failing) == 1 else "s"))
    for it in _sanitise_failing(failing):
        print("  - %s: %s. Evidence: %s"
              % (it.get("id"), it.get("title"),
                 str(it.get("evidence") or "")[:160]))
    print("Artifact withheld: %s (no selections, no slip codes in this "
          "message)." % _strip_lowercase_codes(artifact))
    print("A fix is underway; the next watcher window runs at 06:25 after "
          "the 06:00 delivery (22:45 after the 22:00 early pass). If the "
          "gate clears, the fixed board follows "
          "with a correction note superseding this page; if not, this "
          "WITHHELD page stands.")
    print("Event: %s · Page: %s (%d check%s named)"
          % (os.path.basename(event_file), os.path.basename(page_path),
             n_named, "" if n_named == 1 else "s"))
    return 0



def cmd_emit(run_dir, run_date, artifact, fix_note, ledger_path=None,
             chat_id="chat"):
    """Emit the withheld event, explicit hard blockers included.

    The gate flow returns an error before the explicit blocker
    merge on three paths: a clean verifier with non empty slips
    and no checklist, a missing checklist with no other
    evidence, and a corrupt checklist. An explicit hard
    blockers record must still produce the authoritative
    withheld event and page on those paths, so the morning
    watcher has a record to read and the board owner decision
    is machine readable even when the checklist cannot speak.
    """
    code = _cmd_emit_gate(run_dir, run_date, artifact, fix_note,
                          ledger_path=ledger_path, chat_id=chat_id)
    if code == 5:
        # Absent-state refusal. The explicit blocker fallback
        # must never convert this into an emission.
        return 1
    if code != 1:
        return code
    explicit = _explicit_blockers(run_dir)
    if not explicit:
        return code
    event_file = _event_path(run_dir, run_date)
    page_path = os.path.join(run_dir, "withheld.html")
    generation_id, generation_conflict = _generation_state(
        run_dir, run_date, "hard_blockers.json")
    old = {}
    attempts = []
    previously_fixed = False
    if os.path.exists(event_file):
        try:
            old = _load_event(event_file)
            attempts = old.get("fix_attempts", []) or []
            previously_fixed = old.get("status") == "fixed" or \
                bool(old.get("fixed"))
        except (ValueError, OSError):
            old = {}
            attempts = []
    if old and os.path.isfile(page_path):
        try:
            old_ids = sorted(str(it.get("id")) for it in
                             old.get("failing_checks") or []
                             if isinstance(it, dict))
            with open(page_path, "rb") as _fh:
                _page_bound = hashlib.sha256(
                    _fh.read()).hexdigest() == old.get("page_sha256")
        except (ValueError, OSError):
            old_ids = None
            _page_bound = False
        if old_ids == sorted(str(b.get("id")) for b in explicit) \
                and not previously_fixed and _page_bound \
                and old.get("generation_id") == generation_id \
                and old.get("generation_conflict") == \
                generation_conflict \
                and old.get("artifact") == artifact \
                and _failing_identity(
                    old.get("failing_checks") or []) == \
                _failing_identity(explicit):
            print("ALREADY EMITTED: %s board: this exact WITHHELD "
                  "failure already has its event and page; do not "
                  "send the page again. Event: %s"
                  % (run_date, os.path.basename(event_file)),
                  file=sys.stderr)
            return 4
    if previously_fixed:
        attempts.append({"at_utc": _now_iso(),
                         "note": "gate failed again after a fix; "
                                 "WITHHELD re-issued"})
    event = {
        "run_date": run_date,
        "run_id": os.path.basename(os.path.abspath(run_dir)),
        "generated_at_utc": _now_iso(),
        "status": "withheld",
        "event_type": "WITHHELD",
        "verdict_file": "hard_blockers.json",
        "artifact": artifact,
        "failing_checks": [
            {"id": b.get("id"), "title": b.get("title"),
             "rule": b.get("rule"),
             "blocking": bool(b.get("blocking")),
             "status": b.get("status"),
             "evidence": b.get("evidence")} for b in explicit],
        "checklist_summary": None,
        "fingerprint_files": {},
        "generation_id": generation_id,
        "generation_conflict": generation_conflict,
        "fix_attempts": attempts,
        "fixed": False,
        "fixed_at_utc": None,
        "superseded_by": None,
        "ledger_notice": None,
    }
    _atomic_write_json(event_file, event)
    try:
        _assert_dynamic_code_free(
            explicit, None, artifact, fix_note,
            "hard_blockers.json", generation_id)
        page_html = build_withheld_html(
            run_date=run_date,
            run_dir_name=_strip_lowercase_codes(
                os.path.basename(os.path.abspath(run_dir))),
            artifact=artifact,
            failing=_sanitise_failing(explicit), summary=None,
            checklist_path="hard_blockers.json",
            fix_note=fix_note,
            generation_id=generation_id)
        _assert_page_code_free(page_html)
        page_bytes = page_html.encode("utf-8")
        _atomic_write_bytes(page_path, page_bytes)
    except WithheldPageUnsafeError as exc:
        event["event_type"] = "WITHHELD_PAGE_UNSAFE"
        event["unsafe_tokens"] = exc.tokens
        event["page"] = None
        event["page_sha256"] = None
        event["page_byte_length"] = None
        try:
            os.remove(page_path)
            event["stale_page_removed"] = True
        except FileNotFoundError:
            event["stale_page_removed"] = False
        except OSError:
            event["stale_page_removed"] = False
        bound = _unsafe_bound_bytes(event)
        event["bound_sha256"] = hashlib.sha256(bound).hexdigest()
        event["bound_byte_length"] = len(bound)
        event["ledger_notice"] = _record_notice_best_effort(
            ledger_path or dl.DEFAULT_LEDGER_PATH, run_date,
            event_file,
            "WITHHELD_PAGE_UNSAFE: page NOT sent (code-like "
            "tokens: %s)" % "code-like",
            chat_id=chat_id, source_file=event_file,
            source_sha256=event["bound_sha256"],
            source_byte_length=event["bound_byte_length"],
            dedupe_content={
                "event_type": "WITHHELD_PAGE_UNSAFE",
                "artifact": artifact,
                "tokens": ["code-like"],
                "generation_id": generation_id,
                "generation_conflict": generation_conflict,
                "failing": _failing_identity(explicit),
                "bound_sha256": event["bound_sha256"]})
        _atomic_write_json(event_file, event)
        print("ESCALATION: WITHHELD_PAGE_UNSAFE. The WITHHELD "
              "page for %s failed its code-free self-check "
              "(tokens: %s) and was NOT sent. Event %s updated; "
              "fix the checklist evidence that carried a code "
              "and re-emit."
              % (run_date, "code-like",
                 os.path.basename(event_file)), file=sys.stderr)
        return 3
    except (FileNotFoundError, ValueError, OSError) as exc:
        print("ERROR: could not build withheld page: %s"
              % _strip_lowercase_codes(exc),
              file=sys.stderr)
        return 1
    event["page"] = "withheld.html"
    event["page_sha256"] = hashlib.sha256(page_bytes).hexdigest()
    event["page_byte_length"] = len(page_bytes)
    event["ledger_notice"] = _record_notice_best_effort(
        ledger_path or dl.DEFAULT_LEDGER_PATH, run_date, event_file,
        "WITHHELD page emitted for delivery (chat + Telegram when "
        "wired)", chat_id=chat_id, source_file=page_path,
        dedupe_content={"event_type": "WITHHELD",
                        "artifact": artifact,
                        "generation_id": generation_id,
                        "generation_conflict": generation_conflict,
                        "failing": _failing_identity(explicit),
                        "page_sha256": event["page_sha256"]})
    _atomic_write_json(event_file, event)
    if event["ledger_notice"] == "deduplicated":
        print("ALREADY EMITTED: %s board: this exact WITHHELD "
              "failure is already recorded in the delivery "
              "ledger; do not send the page again. Event: %s"
              % (run_date, os.path.basename(event_file)),
              file=sys.stderr)
        return 4
    print("WITHHELD: %s board, %d failing check%s"
          % (run_date, len(explicit),
             "" if len(explicit) == 1 else "s"))
    for b in _sanitise_failing(explicit):
        print("  - %s: %s" % (b.get("id"), b.get("title")))
    print("Event: %s" % os.path.basename(event_file))
    return 0

def cmd_resolve(run_dir, run_date, superseded_by):
    event_file = _event_path(run_dir, run_date)
    if not os.path.exists(event_file):
        print("ERROR: no withheld event %s to resolve" % _strip_lowercase_codes(event_file),
              file=sys.stderr)
        return 1
    try:
        event = _load_event(event_file)
    except (ValueError, OSError) as exc:
        print("ERROR: withheld event unreadable: %s"
              % _strip_lowercase_codes(exc), file=sys.stderr)
        return 1
    # 20 Dec 2026 P0: resolve is proof-gated, never free text alone.
    # The corrected board must have a passing, fingerprinted
    # checklist before the event may clear.
    try:
        checklist, checklist_name = _load_checklist_named(
            run_dir, _FINAL_CHECKLIST_NAMES)
    except (ValueError, OSError) as exc:
        print("ERROR: resolve refused, checklist unreadable: %s"
              % _strip_lowercase_codes(exc),
              file=sys.stderr)
        return 1
    if checklist_name == "early_checklist.json":
        # The legacy early final name clears only an early event,
        # or an event bound to the same generation. It must never
        # clear a main board withheld event by accident.
        event_verdict = str(event.get("verdict_file") or "")
        same_generation = bool(
            event.get("generation_id")
            and checklist.get("generation_id")
            and event["generation_id"]
            == checklist["generation_id"])
        if not event_verdict.startswith("early_") \
                and not same_generation:
            print("ERROR: resolve refused, early checklist does "
                  "not bind to this withheld event",
                  file=sys.stderr)
            return 1
    binding_problem = _resolve_binding_problem(event, checklist)
    if binding_problem:
        print("ERROR: resolve refused, %s" % _strip_lowercase_codes(binding_problem),
              file=sys.stderr)
        return 1
    failing = gate_failure_items(checklist.get("items", []),
                                 checklist=checklist)
    fp_problem = _fingerprint_failure(run_dir, checklist)
    if _checklist_slips_state(checklist) in ("absent", "corrupt"):
        # A checklist with no slips file, or a corrupt one, is not
        # proof a corrected board shipped, however clean its rows.
        print("ERROR: resolve refused, slips state is %s"
              % _checklist_slips_state(checklist), file=sys.stderr)
        return 1
    gate, gate_malformed = _final_gate(checklist)
    summary = checklist.get("summary")
    if gate.get("blocked") or gate_malformed \
            or ("summary" in checklist
                and not isinstance(summary, dict)) \
            or checklist.get("validator_result_write_failure"):
        print("ERROR: resolve refused, checklist final gate is "
              "blocked", file=sys.stderr)
        return 1
    validator_problem = _validator_state_problem(
        run_dir, run_date, checklist)
    if validator_problem:
        print("ERROR: resolve refused, %s" % _strip_lowercase_codes(validator_problem),
              file=sys.stderr)
        return 1
    if failing or fp_problem:
        print("ERROR: resolve refused, gate still failing: %s%s"
              % (", ".join(_strip_lowercase_codes(i.get("id"))
                           for i in failing),
                 ("; " + _strip_lowercase_codes(fp_problem))
                 if fp_problem else ""),
              file=sys.stderr)
        return 1
    if not str(superseded_by or "").strip():
        print("ERROR: resolve refused, superseded-by proof is empty",
              file=sys.stderr)
        return 1
    event["status"] = "fixed"
    event["fixed"] = True
    event["fixed_at_utc"] = _now_iso()
    event["superseded_by"] = superseded_by
    _atomic_write_json(event_file, event)
    print("withheld event %s marked fixed (superseded by %s)"
          % (os.path.basename(event_file),
             _strip_lowercase_codes(superseded_by)))
    return 0


def cmd_record_attempt(run_dir, run_date, note):
    event_file = _event_path(run_dir, run_date)
    if not os.path.exists(event_file):
        print("ERROR: no withheld event %s to record an attempt on"
              % _strip_lowercase_codes(event_file),
              file=sys.stderr)
        return 1
    try:
        event = _load_event(event_file)
    except (ValueError, OSError) as exc:
        print("ERROR: withheld event unreadable: %s"
              % _strip_lowercase_codes(exc), file=sys.stderr)
        return 1
    event.setdefault("fix_attempts", []).append(
        {"at_utc": _now_iso(), "note": note})
    _atomic_write_json(event_file, event)
    print("recorded fix attempt on %s (%d total)"
          % (os.path.basename(event_file), len(event["fix_attempts"])))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Emit (or resolve) a WITHHELD event + page for a run "
                    "folder whose gate failed.")
    ap.add_argument("run_dir")
    ap.add_argument("--run-date", default=None,
                    help="run date YYYY-MM-DD (default: folder name, else "
                         "today in Africa/Lagos)")
    ap.add_argument("--artifact", default="report.html",
                    help="artifact withheld (default: report.html)")
    ap.add_argument("--fix-note", default=None,
                    help="what the page says about the fix underway")
    ap.add_argument("--resolve", action="store_true",
                    help="mark the withheld event fixed")
    ap.add_argument("--superseded-by", default=None,
                    help="delivery reference for --resolve (e.g. the "
                         "corrected board's delivery)")
    ap.add_argument("--record-attempt", default=None,
                    help="append a fix-attempt note to the event")
    ap.add_argument("--ledger", default=None,
                    help="delivery ledger file for the kind-'notice' "
                         "record (default: hidden_files/"
                         "delivery_ledger.json)")
    ap.add_argument("--chat-id", default="chat",
                    help="chat id for the ledger notice (default: 'chat' "
                         "because the WITHHELD page is delivered in this chat "
                         "today; Telegram carries it too once wired)")
    args = ap.parse_args(argv)
    run_date = args.run_date
    if not run_date:
        base = os.path.basename(os.path.abspath(args.run_dir))
        run_date = base if len(base) == 10 and base[4] == "-" \
            and base[7] == "-" else _today_wat()
    try:
        from datetime import date as _date
        _date.fromisoformat(run_date)
    except (ValueError, TypeError):
        print("ERROR: run date is not a valid date",
              file=sys.stderr)
        return 1
    if args.resolve:
        return cmd_resolve(args.run_dir, run_date, args.superseded_by
                           or "corrected board delivered")
    if args.record_attempt is not None:
        return cmd_record_attempt(args.run_dir, run_date,
                                  args.record_attempt)
    return cmd_emit(args.run_dir, run_date, args.artifact, args.fix_note,
                    ledger_path=args.ledger, chat_id=args.chat_id)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
