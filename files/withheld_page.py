#!/usr/bin/env python3
"""WITHHELD page generator (ORACLE import item 1).

Builds a standalone, mobile-readable HTML page naming the failing
checks and the artifact withheld, from a run folder's ``checklist.json``.

This module is the GENERATOR ONLY. It changes no delivery policy and
no plan text. The delivery policy was SETTLED by Peter on 1 Dec 2026
(~18:03 WAT): when the gate fails, the WITHHELD page IS SENT, to the
same channels as the normal delivery (this chat now, Telegram too once
it is wired), naming the failing checks and what was withheld; a fix is
attempted (monitor + fix loop, see plan §16), and the page states that a
fix is underway and when the board will follow if fixed. The page is
sent regardless of the fix outcome — never silently missing. That policy
lives in plan §16; this module only builds the page, with the failing
checks named from the checklist evidence -- never invented.

GOAT AI-OWN DESIGN (correction C2, 1 Dec 2026): ORACLE RETIRED their
WITHHELD page on 2026-11-22 after it leaked 12 unchecked booking codes;
at HEAD a harness FAIL sends one short Telegram text plus a JSON
diagnostic on disk, with no ledger notice write. Peter's decision to
SEND the page stands, but it is a GOAT AI-own design, not a copy of
ORACLE's current behaviour. Only the SAFE shape is copied:
``withheldBoardView`` empties every list and strips slips — this page
carries NO selections, NO slip codes and NO prices (the sub-line says so
in plain text), and the generator PROVES it: every dynamic field is
stripped of code-like tokens before rendering (strip_codes) and the
finished page is asserted code-free (assert_code_free) before it is
returned. A page that carried an unchecked code would be the 22 Nov
leak again.

Input: a checklist.json in the run_checklist.py shape (a dict with an
``items`` list; each item has ``id``, ``title``, ``status``,
``blocking``, ``evidence``). Also tolerates a bare list of items.
Output: a standalone HTML file (inline CSS, no external assets) that
reads on a phone, in light and dark mode.

Stdlib only. No network, no sends.
"""
import argparse
import hashlib
import html
import json
import os
import re
import stat
import sys
import tempfile
from datetime import datetime, timezone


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


def load_checklist_items(checklist_path):
    """Return the items list from a checklist.json file.

    Raises FileNotFoundError if the file is missing and ValueError if
    it is not valid JSON or not the expected shape.
    """
    try:
        with open(checklist_path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        raise
    except (ValueError, UnicodeDecodeError, OSError) as exc:
        raise ValueError("checklist %s is unreadable: %s"
                         % (checklist_path, exc))
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict) and isinstance(data.get("items"), list):
        items = data["items"]
    else:
        raise ValueError("checklist %s has no 'items' list"
                         % checklist_path)
    return items, data if isinstance(data, dict) else {}


def failing_items(items):
    """FAIL items (blocking ones first), each as a plain dict."""
    fails = [it for it in items if it.get("status") == "FAIL"]
    fails.sort(key=lambda it: (not it.get("blocking", False),
                              str(it.get("id", ""))))
    return fails


# Booking codes are six uppercase letters/digits (e.g. QV2EF0, HQS04D).
# The WITHHELD page must never carry one — ORACLE's retired page leaked
# 12 unchecked codes on 2026-11-22 (correction C2, 1 Dec 2026).
# A token only counts as code-like when it MIXES letters and digits:
# every Bookie code observed (Q0HCD3, WR5HNJ, RAZ7QE, NU4BPM, QV2EF0,
# HQS04D, U2TF86, ...) does. Pure-letter words ("ORACLE" in the footer)
# and pure-digit fragments (the microseconds of the generated timestamp)
# are not codes, and treating them as such would make the page
# unrenderable.
CODE_LIKE = re.compile(r"\b[A-Z0-9]{6}\b")

class WithheldPageUnsafeError(ValueError):
    """The rendered WITHHELD page carries a code-like token.

    Raised by assert_code_free (a subclass of ValueError, so existing
    ValueError handlers still catch it). The page must NOT be sent;
    emit_withheld.py escalates this as a withheld-event of type
    WITHHELD_PAGE_UNSAFE (plan §A1, C1 §8.1) and exits 3. The
    ``tokens`` attribute lists the offending tokens for the fix run.
    """

    def __init__(self, message, tokens=None):
        super().__init__(message)
        self.tokens = sorted(set(tokens or []))

_CODE_ALLOWLIST = frozenset({"ORACLE"})


def _is_code_like(token):
    # Pure-letter codes exist (KUHRCD, 16 Dec leak through
    # evidence): any 6-char uppercase token is code-like except
    # the page's own static vocabulary. Pure digits stay exempt
    # (timestamp fragments).
    if token in _CODE_ALLOWLIST:
        return False
    return any(c.isalpha() for c in token)

def strip_codes(text):
    """Remove code-like tokens (6 mixed letters/digits) from a dynamic
    field before it is rendered on the WITHHELD page. A checklist
    evidence string could name a code in passing; it must never reach the
    page. The replacement is visible so a stripped page is auditable."""
    return CODE_LIKE.sub(
        lambda m: "[code removed]" if _is_code_like(m.group(0))
        else m.group(0), str(text))

def assert_code_free(page):
    """Raise WithheldPageUnsafeError if the rendered page still carries
    a code-like token. Called on the finished page before it is
    returned — the provably-code-free guarantee. The caller must NOT
    send a page that trips this; the failure escalates as
    WITHHELD_PAGE_UNSAFE (plan §A1, C1 §8.1)."""
    found = [t for t in CODE_LIKE.findall(page) if _is_code_like(t)]
    if found:
        raise WithheldPageUnsafeError(
            "WITHHELD page carries code-like token(s): %s. The page must "
            "never carry a booking code (see the 22 Nov 2026 leak)"
            % ", ".join(sorted(set(found))),
            tokens=found)


_CLASSIFICATION = None


def _cosmetic_ids():
    """Cosmetic (SOFT) checklist ids from the written classification.

    Slice C item 4 (16 Dec 2026): hard versus cosmetic is decided by
    checklist_classification.json, never by the mutable ``blocking``
    flag inside a run's checklist.json, so a flipped flag cannot
    relabel a hard failure cosmetic. An unreadable classification
    returns no cosmetic ids: every failure is then hard (fail
    closed), never disclosed-and-delivered on a guess.
    """
    global _CLASSIFICATION
    if _CLASSIFICATION is None:
        try:
            path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "checklist_classification.json")
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
            _CLASSIFICATION = {
                str(it["id"]) for it in doc.get("items") or []
                if isinstance(it, dict) and it.get("id")
                and it.get("class") == "SOFT"
                and it.get("blocking") is False}
        except (OSError, ValueError, TypeError):
            _CLASSIFICATION = set()
    return _CLASSIFICATION


def _normalised(item):
    """Copy with a readable status; unknown/missing reads PENDING."""
    it = dict(item) if isinstance(item, dict) else {"id": "unknown"}
    status = str(it.get("status") or "").strip().upper()
    it["status"] = status if status in (
        "PASS", "WARN", "N/A", "FAIL", "PENDING") else "PENDING"
    # The written classification decides, not the run-folder flag.
    it["blocking"] = str(it.get("id")) not in _cosmetic_ids()
    return it


def gate_failure_items(items, checklist=None):
    """The gate-failure set (Peter's WITHHELD policy, 1 Dec 2026):
    every hard FAIL plus every hard PENDING (a PENDING hard item
    stops a --final run, so it withholds just like a FAIL). Hard
    items first, then by id. rep-deliver and wa-deliver PENDING are
    EXCLUDED: they are PENDING by design at checklist time (the
    checklist runs before delivery) and listing them would put a
    spurious failure on every WITHHELD page. A validator exit other
    than 0 in the checklist record is hard too (Slice C item 4):
    no validator check is named cosmetic in advance, so an exit 1
    board withholds even when slip-validate was recorded WARN.
    """
    bad = []
    if not items:
        bad.append({"id": "checklist-empty", "blocking": True,
                    "status": "FAIL", "title": "Checklist complete",
                    "evidence": "checklist has no items; an empty or "
                                "truncated checklist never passes"})
    for raw in items or []:
        it = _normalised(raw)
        if not it["blocking"]:
            continue
        if it.get("id") in ("rep-deliver", "wa-deliver") \
                and it["status"] == "PENDING":
            continue
        if it["status"] in ("FAIL", "PENDING"):
            bad.append(it)
    if checklist is not None:
        exit_code = checklist.get("validator_exit") \
            if isinstance(checklist, dict) else None
        if not (isinstance(exit_code, int)
                and not isinstance(exit_code, bool)
                and exit_code == 0):
            bad.append({
                "id": "validator-exit", "blocking": True,
                "status": "FAIL",
                "title": "Board validator exit",
                "evidence": "validate_board.py exit %r recorded in "
                            "checklist.json; validator failure is "
                            "hard, never cosmetic" % (exit_code,)})
    bad.sort(key=lambda it: (it.get("status") != "FAIL",
                             str(it.get("id", ""))))
    return bad


def fingerprint_failures(run_dir, checklist):
    """Hard failure when the checklist fingerprint no longer matches.

    17 Dec 2026 board proof: the checklist bound slips.json, a
    later rebook rewrote slips.json, and delivery still went out
    on the stale checklist. The fingerprint is the proof the
    checklist checked the files being delivered, so a missing
    fingerprint entry, a missing file, or a hash mismatch
    withholds until run_checklist.py is re-run. Names must be
    plain basenames inside the run folder. A checklist with no
    fingerprint at all withholds too: it cannot prove it checked
    the files being delivered, and run_checklist.py always
    writes one, so a real board is always bound.
    """
    fp = checklist.get("board_fingerprint") \
        if isinstance(checklist, dict) else None
    stale = []
    if checklist is not None and not (isinstance(fp, dict) and fp):
        stale.append("board fingerprint missing; checklist is not "
                     "bound to the files being delivered")
    if isinstance(fp, dict) and fp:
        for key in ("verdicts", "slips"):
            entry = fp.get(key)
            name = entry.get("file") if isinstance(entry, dict) else None
            want = entry.get("sha256") if isinstance(entry, dict) else None
            if not name or not want or os.path.basename(name) != name:
                stale.append("%s fingerprint entry missing or unsafe"
                             % key)
                continue
            try:
                h = hashlib.sha256()
                with open(os.path.join(run_dir, name), "rb") as f:
                    for chunk in iter(lambda: f.read(1 << 20), b""):
                        h.update(chunk)
            except OSError:
                stale.append("%s missing from run folder" % name)
                continue
            if h.hexdigest() != want:
                stale.append("%s changed after the checklist was "
                             "generated" % name)
    if not stale:
        return []
    return [{"id": "board-fingerprint", "blocking": True,
             "status": "FAIL", "title": "Board fingerprint fresh",
             "evidence": "; ".join(stale) + "; re-run "
                         "run_checklist.py --final against the "
                         "current files before delivery"}]



def manifest_failures(run_dir):
    """Stale manifest blocks coded board delivery (lane 269).

    Exact withheld notices bypass delivery_decision at their
    senders, so this refusal never blocks the honest withheld
    notice. A coded board beside a stale manifest record must
    not deliver: readers trust that record for slip totals.
    """
    path = os.path.join(run_dir, "manifest.json")
    try:
        with open(path, encoding="utf-8") as f:
            manifest = json.load(f)
    except (OSError, ValueError) as exc:
        return [{"id": "manifest-stale", "blocking": True,
                 "status": "FAIL", "title": "Manifest fresh",
                 "evidence": "manifest.json missing or "
                 "unreadable (%s); delivery refused until "
                 "manifest, gate and checklist rerun on the "
                 "current slips" % type(exc).__name__}]
    try:
        import run_manifest
        problems = run_manifest.check_manifest_against_run(
            manifest, run_dir)
    except Exception as exc:  # fail closed, never send stale
        problems = ["manifest check failed (%s)" % type(exc).__name__]
    if not problems:
        return []
    return [{"id": "manifest-stale", "blocking": True,
             "status": "FAIL", "title": "Manifest fresh",
             "evidence": "; ".join(problems) +
             "; delivery refused until manifest, gate and "
             "checklist rerun on the current slips"}]


def delivery_decision(items, checklist=None, run_dir=None):
    """Hard FAIL/PENDING withholds; cosmetic disclosed on the board.

    Slice 3 (15 Dec 2026 audit): a revised board was delivered with
    a blocking book-verify FAIL. Slice C item 4 (16 Dec 2026) adds
    the written hard/cosmetic split: classification decides, an
    unknown check is hard, and validator exit 1 is hard. Delivery
    entry points consult this before sending: any hard failure
    (rep-deliver/wa-deliver PENDING exempt, they close BY delivery)
    means WITHHELD, no delivery on any channel. Cosmetic
    FAIL/PENDING items never withhold, but they are named in the
    delivery disclosure on the board face, never silently dropped.
    """
    blocking = gate_failure_items(items or [], checklist=checklist)
    if run_dir is not None:
        blocking = blocking + fingerprint_failures(run_dir, checklist)
        blocking = blocking + manifest_failures(run_dir)
    cosmetic = [it for it in (_normalised(raw) for raw in items or [])
                if not it["blocking"]
                and it["status"] in ("FAIL", "PENDING")]
    cosmetic.sort(key=lambda it: str(it.get("id", "")))
    return {"withhold": bool(blocking), "blocking": blocking,
            "cosmetic": cosmetic}


def _reader_wording():
    """The sibling reader wording module, loaded by path.

    A plain import can return a stale copy another module
    loaded from a different tree. The sibling file is the
    version synced with this one.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import reader_wording
    return reader_wording


def cosmetic_disclosure(items):
    """One board-visible line naming cosmetic failures, or None.

    The line rides on Telegram text and captions at send
    time and inside WhatsApp and main chat text, so it
    cleans whole here at its producer (lane 119): a check
    code carrying a banned token prints in full words. A
    wording failure never suppresses the board and never
    ships the shorthand either; it falls back to a generic
    line naming only the count.
    """
    cosmetic = delivery_decision(items)["cosmetic"]
    if not cosmetic:
        return None
    line = ("Cosmetic checklist failures disclosed (non-blocking, "
            "board not withheld for these): "
            + "; ".join(f"{it.get('id')} {it.get('status')}"
                        for it in cosmetic))
    try:
        return _reader_wording().clean_and_scan_channel(
            line, "cosmetic disclosure")
    except Exception:
        return ("Cosmetic checklist failures disclosed "
                "(non-blocking, board not withheld for these): "
                "%d cosmetic check(s) failed or pending; detail "
                "in the report checks section." % len(cosmetic))


def build_withheld_html(*, run_date, run_dir_name, artifact, failing,
                        summary=None, checklist_path=None,
                        generated_at_utc=None, fix_note=None,
                        generation_id=None):
    """Render the WITHHELD page as a string.

    ``failing``: list of checklist items with status FAIL (or blocking
    PENDING — see gate_failure_items). When empty, the page states
    plainly that no blocking check failed and nothing was withheld (the
    generator still builds a page -- callers use it to prove the
    "nothing withheld" case, not to claim a delivery).
    ``artifact``: the artifact withheld, e.g. "report.html".
    ``fix_note``: what the page says about the fix (Peter's decision:
    the page must state a fix is underway and when the board will follow
    if fixed). Defaults to the standard next-check wording.
    """
    generated_at_utc = generated_at_utc or datetime.now(
        timezone.utc).isoformat()
    esc = html.escape

    if failing:
        headline = "Board withheld: %d failing check%s" % (
            len(failing), "" if len(failing) == 1 else "s")
        sub = ("The %s GOAT AI board did not pass its run checklist, so "
               "the %s was NOT delivered. The failing checks are listed "
               "below, with the evidence the checklist recorded. Nothing "
               "on this page is a selection, a slip code, or a price."
               % (esc(run_date), esc(artifact)))
        fix_note = fix_note or (
            "A fix is underway: the failing checks are being worked on now, "
            "and the board will follow as soon as the gate clears. The next "
            "watcher window runs at 06:25 after the 06:00 delivery (22:45 "
            "after the 22:00 early pass), and a fixed board is delivered "
            "with a short correction note superseding this page. "
            "If the fix does not clear in time, this WITHHELD page stands and "
            "the fix continues. A blocked morning never looks like a dead "
            "worker.")
        fix_html = "<p class=\"fix\">%s</p>" % esc(strip_codes(fix_note))
    else:
        headline = "Nothing withheld: no failing checks"
        sub = ("The %s GOAT AI run checklist recorded no FAIL items, so "
               "no artifact was withheld on checklist grounds. This page "
               "was generated as a no-withhold record."
               % esc(run_date))
        fix_html = ""

    rows = []
    for it in failing:
        rows.append(
            "<section class=\"fail\">"
            "<h2>%s <span class=\"badge\">%s</span></h2>"
            "<p class=\"title\">%s</p>"
            "<p class=\"meta\">Rule: %s</p>"
            "<p class=\"evidence\">Evidence: %s</p>"
            "</section>" % (
                esc(strip_codes(str(it.get("id", "?")))),
                esc("BLOCKING" if it.get("blocking") else "non-blocking"),
                esc(strip_codes(str(it.get("title", "")))),
                esc(strip_codes(str(it.get("rule", "")))),
                esc(strip_codes(str(it.get("evidence", "")))),
            ))
    fails_html = "\n".join(rows) if rows else (
        "<p class=\"ok\">No FAIL items in the checklist.</p>")

    summary_html = ""
    if isinstance(summary, dict) and summary:
        cells = "".join(
            "<span><b>%s</b> %s</span>"
            % (esc(strip_codes(str(k))), esc(strip_codes(str(v))))
            for k, v in summary.items())
        summary_html = "<p class=\"summary\">Checklist tally: %s</p>" % cells

    checklist_line = ""
    if checklist_path:
        checklist_line = ("<p class=\"source\">Source checklist: %s</p>"
                          % esc(str(checklist_path)))

    generation_meta = (
        '<meta name="board-generation" content="%s">\n'
        '<meta name="board-generation-id" content="%s">\n'
        % (esc(str(generation_id), quote=True),
           esc(str(generation_id), quote=True))
        if generation_id else "")
    page = ("""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
""" + generation_meta + """<meta name="viewport" content="width=device-width, initial-scale=1">
<title>GOAT AI board withheld (%s)</title>
<style>
  :root { color-scheme: light dark; }
  body { font-family: -apple-system, "Segoe UI", Roboto, sans-serif;
         margin: 0 auto; max-width: 640px; padding: 16px;
         line-height: 1.5; }
  h1 { font-size: 1.3rem; margin: 0.2rem 0 0.5rem; }
  h2 { font-size: 1rem; margin: 0 0 0.3rem; }
  .banner { border: 2px solid #cf222e; border-radius: 8px;
            padding: 12px; margin-bottom: 16px; }
  .banner.ok { border-color: #1a7f37; }
  .fail { border: 1px solid #cf222e; border-left: 6px solid #cf222e;
          border-radius: 6px; padding: 10px 12px; margin: 12px 0; }
  .badge { background: #cf222e; color: #fff; border-radius: 4px;
           font-size: 0.7rem; padding: 2px 6px; vertical-align: middle; }
  .title { font-weight: 600; margin: 0.2rem 0; }
  .meta, .evidence { font-size: 0.9rem; margin: 0.2rem 0; }
  .summary span { margin-right: 12px; }
  .source, .foot { font-size: 0.8rem; opacity: 0.75; }
  .fix { border: 1px solid #1a7f37; border-left: 6px solid #1a7f37;
         border-radius: 6px; padding: 10px 12px; margin: 12px 0; }
  .ok { color: #1a7f37; }
</style>
</head>
<body>
<div class="banner%s">
<h1>%s</h1>
<p>%s</p>
<p>Run: %s &middot; run folder: %s &middot; artifact withheld: %s</p>
%s
%s
</div>
%s
%s
<p class="foot">Generated %s, Coordinated Universal Time, by the
GOAT AI withheld page generator. This page names failing checks only; it is not
a board, and it carries no selections or slip codes. Delivery policy
(Peter, 1 Dec 2026): on a failed gate this page IS sent, to the same
channels as the normal delivery, and a fix is attempted. The page is
sent regardless of the fix outcome, never silently missing.</p>
</body>
</html>
""" % (esc(run_date),
       "" if failing else " ok",
       esc(headline), sub,
       esc(run_date), esc(run_dir_name), esc(artifact),
       summary_html,
       fix_html,
       fails_html,
       checklist_line,
       esc(generated_at_utc)))
    # Whole reader surface proof (lane 114): recorded failure
    # text is rewritten into full words and the finished page
    # is scanned whole before it can ship. A wording failure
    # must never suppress the withheld notice itself, so any
    # failure here falls back to a minimal safe page that
    # names the withholding without copying recorded evidence.
    try:
        page = _reader_wording().clean_and_scan(
            page, "withheld page")
    except Exception:
        if failing:
            page = (
                "<!DOCTYPE html>\n<html lang=\"en\"><head>"
                "<meta charset=\"utf-8\">" + generation_meta +
                "<meta name=\"viewport\" content=\"width=device-width, "
                "initial-scale=1\">"
                "<title>Board withheld</title></head><body>"
                "<h1>Board withheld for %s</h1>"
                "<p>The board did not pass its release checks, so "
                "nothing was booked or delivered. A fix is underway "
                "and the board will follow if the checks pass. This "
                "page carries no selections and no slip codes. The "
                "full failure detail could not be printed safely, "
                "so only this plain notice is shown.</p>"
                "</body></html>\n" % esc(run_date))
        else:
            page = (
                "<!DOCTYPE html>\n<html lang=\"en\"><head>"
                "<meta charset=\"utf-8\">" + generation_meta +
                "<meta name=\"viewport\" content=\"width=device-width, "
                "initial-scale=1\">"
                "<title>Nothing withheld</title></head><body>"
                "<h1>Nothing withheld for %s</h1>"
                "<p>The run checklist recorded no failing checks, "
                "so no board was withheld on checklist grounds. "
                "This plain record carries no selections and no "
                "slip codes. The full checklist detail could not "
                "be printed safely, so only this plain notice is "
                "shown.</p>"
                "</body></html>\n" % esc(run_date))
    if generation_id and 'name="board-generation"' not in page:
        # The minimal fallback page still names its generation,
        # so a withheld notice can never be mistaken for a
        # notice from another board.
        page = page.replace(
            "<head>", "<head>" + generation_meta, 1)
    # Correction C2 (1 Dec 2026): the page must be provably code-free.
    assert_code_free(page)
    return page


def _records_generation_conflict(value):
    """True when a truthy generation_conflict sits anywhere inside."""
    stack = [value]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            if current.get("generation_conflict"):
                return True
            stack.extend(current.values())
        elif isinstance(current, (list, tuple)):
            stack.extend(current)
    return False


def build_withheld_page(run_dir, *, checklist_file=None,
                        output_path=None, run_date=None,
                        artifact="report.html", fix_note=None):
    """Build the WITHHELD page for a run folder. Returns the output path.

    Defaults: checklist ``<run_dir>/checklist.json``, output
    ``<run_dir>/withheld.html``, run_date from the folder name (or
    today's date in WAT terms if the name is not a date).
    The page names the gate-failure set: blocking FAIL plus blocking
    PENDING items (Peter's WITHHELD policy, 1 Dec 2026).
    """
    run_dir = os.path.abspath(run_dir)
    checklist_file = checklist_file or os.path.join(run_dir,
                                                    "checklist.json")
    output_path = output_path or os.path.join(run_dir, "withheld.html")
    run_date = run_date or os.path.basename(run_dir.rstrip(os.sep))
    items, meta = load_checklist_items(checklist_file)
    fails = gate_failure_items(items, checklist=meta)
    summary = meta.get("summary") if isinstance(meta, dict) else None
    page = build_withheld_html(
        run_date=run_date,
        run_dir_name=os.path.basename(run_dir.rstrip(os.sep)),
        artifact=artifact,
        failing=fails,
        summary=summary,
        checklist_path=os.path.basename(checklist_file),
        fix_note=fix_note,
        generation_id=(
            meta.get("generation_id")
            if isinstance(meta, dict)
            and not _records_generation_conflict(meta)
            else None),
    )
    _atomic_write_bytes(output_path, page.encode("utf-8"))
    return output_path, len(fails)


def main(argv):
    parser = argparse.ArgumentParser(
        description="Build a WITHHELD HTML page from a run folder's "
                    "checklist.json (ORACLE import item 1). Generator "
                    "only -- it sets no delivery policy.")
    parser.add_argument("run_dir", help="run folder containing "
                        "checklist.json")
    parser.add_argument("--checklist", default=None,
                        help="checklist.json path (default: "
                             "<run_dir>/checklist.json)")
    parser.add_argument("--output", default=None,
                        help="output HTML path (default: "
                             "<run_dir>/withheld.html)")
    parser.add_argument("--run-date", default=None,
                        help="run date, e.g. 2026-12-02 (default: folder "
                             "name)")
    parser.add_argument("--artifact", default="report.html",
                        help="artifact withheld (default: report.html)")
    parser.add_argument("--fix-note", default=None,
                        help="what the page says about the fix underway "
                             "(default: the standard next-check wording)")
    args = parser.parse_args(argv)
    try:
        path, n_fail = build_withheld_page(
            args.run_dir, checklist_file=args.checklist,
            output_path=args.output, run_date=args.run_date,
            artifact=args.artifact, fix_note=args.fix_note)
    except (FileNotFoundError, ValueError, OSError) as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 1
    print("wrote %s (%d failing check%s named)"
          % (path, n_fail, "" if n_fail == 1 else "s"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
