#!/usr/bin/env python3
"""Early-pass checklist artifacts stage (17 Dec 2026).

The early checklist reads artifacts the early chain never
produced, because each producer only knew main-board input names
and only the main pipeline ran it:

  acq-xg-fresh     xg_join_<date>.json (xg_join.py, step 6a)
  an-scored-share  scored_share.json (build_report.py header census)
  rep-fixtures     all_fixtures_<date>.html (step 9B builder)
  rep-build        early_report.html (this module, lane 123)

The first three FAILed on the 17 Dec early board as "missing",
which says nothing about the board itself. The report item is
blocking: lane 112 made the early pre-booking checklist a
governing record, and with no early report file the item read
not applicable, so release gate composition refused every early
booking by that name. This stage runs the producers against the
early_* inputs, deterministically, from merge_early (merge and
rebuild modes) before booking:

1. Expected goals join into early_verdicts.json. A refused or
   stale preparation still writes the failed report and the
   board ships goals-only; the failure is disclosed, never
   hidden and never stale-joined.
2. Scored-share census from early_verdicts + early_events + the
   priced early candidates (market/outcome mapped through
   early_label_map for dumps written before candidates carried
   them). Same census math and floor as the main board.
3. All-fixtures file built with build_fixtures_file.py --early
   and verified with verify_fixtures_file.py --early (same 9
   checks). On any failure the stale HTML is removed and
   all_fixtures_withheld_<date>.txt names the failing step, so a
   previous board's file can never read as this board's.
4. Early report built last, from the final early verdicts and
   slips after the expected goals join has settled the verdict
   bytes. On any failure the stale early_report.html is removed,
   so the blocking report item reads not applicable and
   composition refuses by name instead of passing on a previous
   board's report. No exemption is invented for the item.

The first three outcomes do not block booking by themselves
(they are non-blocking checklist items by design). The report
outcome blocks through the checklist and composition, exactly
as the main board report item does. Every outcome is returned
and printed so the checklist and the delivery message can name
it honestly.
"""
import html
import json
import os
import re
import stat
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import reader_wording


def _priced_lines(run_dir):
    """(eventId, market, outcome) lines the early driver priced."""
    path = os.path.join(run_dir, "early_candidates.json")
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    from early_label_map import LABEL_MAP
    lines = set()
    items = doc.items() if isinstance(doc, dict) else []
    for eid, rec in items:
        if not isinstance(rec, dict):
            continue
        for cand in rec.get("candidates") or []:
            if not isinstance(cand, dict):
                continue
            market = cand.get("market")
            outcome = cand.get("outcome")
            if not (market and outcome):
                mapped = LABEL_MAP.get(cand.get("label"))
                if mapped:
                    market, outcome = mapped
            if market and outcome:
                lines.add((eid, market, outcome))
    if not lines:
        raise ValueError(
            "early_candidates.json holds no priced candidate lines")
    return lines


def _xg_join(run_dir, date):
    import xg_join
    code, report = xg_join.run(run_dir, date,
                               verdicts_name="early_verdicts.json")
    return {"status": report.get("status"), "exit": code,
            "evidence": "; ".join(
                (report.get("freshness") or {}).get("failures") or [])
            or "joined into early_verdicts.json"}


def _scored_share(run_dir, date):
    import scored_share
    census = scored_share.compute_scored_share(
        run_dir, verdicts_name="early_verdicts.json",
        events_name="early_events.json",
        scored_lines=_priced_lines(run_dir))
    scored_share.write_scored_share(run_dir, census)
    return {"status": "unavailable" if census.get("unavailable")
            else "ok",
            "evidence": census.get("unavailable") or
            "%d of %d markets scored" % (census["markets_scored"],
                                         census["markets_offered"])}


def _all_fixtures(run_dir, date):
    here = os.path.dirname(os.path.abspath(__file__))
    html_name = "all_fixtures_%s.html" % date
    html_path = os.path.join(run_dir, html_name)
    withheld_path = os.path.join(
        run_dir, "all_fixtures_withheld_%s.txt" % date)

    def _withhold(reason):
        # Never leave a stale file to read as this board's.
        for stale in (html_path,
                      os.path.join(run_dir,
                                   "all_fixtures_%s.manifest.json"
                                   % date)):
            try:
                os.unlink(stale)
            except OSError:
                pass
        # Lane 119: this notice reaches Telegram and WhatsApp
        # channel text, so the recorded reason cleans and
        # scans whole here. A wording failure falls back to
        # a generic notice, never suppressing the withholding.
        notice_text = ("All fixtures file withheld for %s: %s"
                       % (date, reason))
        try:
            notice_text = reader_wording.clean_and_scan_channel(
                notice_text, "channel")
        except reader_wording.ReaderWordingError:
            notice_text = reader_wording.clean_and_scan_channel(
                "All fixtures file withheld for %s. The "
                "recorded reason could not be printed in full "
                "words, so it is not repeated here." % date,
                "channel")
        with open(withheld_path, "w", encoding="utf-8") as f:
            f.write(notice_text + "\n")
        return {"status": "withheld", "evidence": reason}

    build = subprocess.run(
        [sys.executable, os.path.join(here, "build_fixtures_file.py"),
         "--run-dir", run_dir, "--date", date, "--early"],
        capture_output=True, text=True, timeout=600)
    if build.returncode != 0 or not os.path.isfile(html_path):
        return _withhold("builder exit %d: %s" % (
            build.returncode,
            (build.stderr or build.stdout or "").strip()[-300:]))
    verify = subprocess.run(
        [sys.executable, os.path.join(here, "verify_fixtures_file.py"),
         "--run-dir", run_dir, "--html", html_path, "--early"],
        capture_output=True, text=True, timeout=600)
    summary = [ln for ln in verify.stdout.splitlines()
               if ln.startswith(("SUMMARY:", "FAILED:"))]
    if verify.returncode != 0:
        return _withhold("verify_fixtures_file.py exit %d: %s" % (
            verify.returncode, "; ".join(summary) or
            (verify.stderr or "").strip()[-300:]))
    try:
        os.unlink(withheld_path)
    except OSError:
        pass
    return {"status": "ok",
            "evidence": "; ".join(summary).replace(
                "SUMMARY: ", "") or "9/9 checks passed"}


def _load_doc(run_dir, name, required=True):
    path = os.path.join(run_dir, name)
    if not os.path.exists(path):
        if required:
            raise ValueError("%s is missing; the early report "
                             "cannot be built from an absent "
                             "board file" % name)
        return None
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    if not isinstance(doc, dict):
        raise ValueError("%s is not a JSON object" % name)
    return doc


def _generation_of(doc, name):
    for key in ("generation_id", "board_generation_id",
                "artefact_generation_id", "artifact_generation_id"):
        value = doc.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    raise ValueError(
        "%s carries no generation identity; the early report "
        "must never dress an unstamped board as a governed one"
        % name)


_GENERATION_KEYS = ("generation_id", "board_generation_id",
                    "artefact_generation_id",
                    "artifact_generation_id")
_BOOKED_STATUSES = frozenset({"booked", "journaled",
                              "skipped_journaled"})
_CANCELLED_STATUSES = frozenset({"cancelled", "canceled",
                                 "superseded"})


def _record_generation(record):
    if not isinstance(record, dict):
        return None
    for key in _GENERATION_KEYS:
        value = record.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _generation_matches(doc, entry, generation):
    """True only when the code belongs to this board generation.

    An entry identity wins over its document identity. A
    document that records a generation conflict, or whose own
    identity is another generation, never lends its codes to
    this board. A legacy record with no identity at all is
    accepted only through the status checks in _booked_codes,
    because the earliest codes files carried no identity.
    """
    entry_generation = _record_generation(entry)
    if entry_generation is not None:
        return entry_generation == generation
    if isinstance(doc, dict) and doc.get("generation_conflict"):
        return False
    doc_generation = _record_generation(doc)
    return doc_generation is None or doc_generation == generation


def _status_of(entry):
    return str(entry.get("status") or "").strip().lower().replace(
        "-", "_").replace(" ", "_")


def _slip_entries(doc):
    slips = (doc or {}).get("slips")
    if isinstance(slips, dict):
        return [(name, entry) for name, entry in slips.items()
                if isinstance(entry, dict)]
    if isinstance(slips, list):
        return [(entry.get("category") or entry.get("name"), entry)
                for entry in slips if isinstance(entry, dict)]
    return []


_NON_CODE_FIELDS = {
    "category", "display_name", "reason", "status", "eventid",
    "event_id", "market", "outcome", "specifier", "bound_market",
    "bound_specifier", "bound_outcome", "name", "note", "text",
    "reissued_code", "new_code", "verified", "legs",
    "booked_legs"}


def _cancelled_codes(codes_doc, booking_doc=None):
    """Cancelled or superseded codes, code to slip name.

    This carries the same precise walking logic as the
    established cancelled code reader in build_report.py,
    because the early report must honour every field that
    reader honours: a code or old_code field, plain and
    comma joined strings in a cancelled list, category maps
    whose values are codes or records, code-as-key rows
    saying cancelled in any shape, a supersedes sentence or
    record list, and per-entry cancelled_codes, superseded,
    superseded_entry and superseded_entries fields. Nested
    leg fields and other named data are never codes. A code
    named here always wins over a booked entry with the same
    code in either early document and never receives a load
    link.
    """
    cancelled = {}

    def add(name, code):
        parts = []
        if isinstance(code, (list, tuple)):
            for item in code:
                parts.extend(str(item or "").split(","))
        else:
            parts = str(code or "").split(",")
        for part in parts:
            part = part.strip()
            if part:
                cancelled.setdefault(
                    part.upper(),
                    str(name or "cancelled slip"))

    def walk(name, value, depth=0):
        if depth > 12:
            return
        if isinstance(value, str):
            add(name, value)
        elif isinstance(value, dict):
            if value.get("code") or value.get("old_code"):
                add(value.get("display_name")
                    or value.get("category") or name,
                    value.get("code") or value.get("old_code"))
                return
            for key, item in value.items():
                key_text = str(key)
                if re.fullmatch(r"[A-Za-z0-9]{5,10}", key_text) \
                        and (item is True
                             or (isinstance(item, str)
                                 and item.strip().lower() in
                                 _CANCELLED_STATUSES)
                             or (isinstance(item, dict) and (
                                 item.get("cancelled")
                                 or _status_of(item) in
                                 _CANCELLED_STATUSES))):
                    add(name, key_text)
                elif isinstance(item, str):
                    if key_text.lower() not in \
                            _NON_CODE_FIELDS and all(
                            re.fullmatch(r"[A-Za-z0-9]{5,10}",
                                         part.strip())
                            for part in item.split(",")
                            if part.strip()):
                        add(key_text, item)
                elif isinstance(item, (dict, list, tuple)):
                    if key_text.lower() not in _NON_CODE_FIELDS:
                        walk(key_text, item, depth + 1)
        elif isinstance(value, (list, tuple)):
            for item in value:
                walk(name, item, depth + 1)

    for doc in (codes_doc, booking_doc):
        if isinstance(doc, list):
            entries = [entry for entry in doc
                       if isinstance(entry, dict)]
            for entry in entries:
                name = (entry.get("display_name")
                        or entry.get("category")
                        or "cancelled slip")
                walk(name, entry.get("cancelled_codes"))
                walk(name, entry.get("superseded"))
                walk(name, entry.get("superseded_entry"))
                walk(name, entry.get("superseded_entries"))
                if entry.get("cancelled") or _status_of(entry) \
                        in _CANCELLED_STATUSES:
                    add(name, entry.get("code"))
            continue
        if not isinstance(doc, dict):
            continue
        walk("cancelled slip", doc.get("cancelled_codes"))
        walk("superseded slip", doc.get("superseded_codes"))
        supersedes = doc.get("supersedes")
        if isinstance(supersedes, str):
            for code in re.findall(r"\b[A-Z0-9]{6}\b",
                                   supersedes):
                add("superseded slip", code)
        elif supersedes is not None:
            walk("superseded slip", supersedes)
        for name, entry in _slip_entries(doc):
            entry_name = (entry.get("display_name")
                          or entry.get("category") or name
                          or "cancelled slip")
            walk(entry_name, entry.get("superseded"))
            walk(entry_name, entry.get("superseded_entry"))
            walk(entry_name, entry.get("superseded_entries"))
            walk(entry_name, entry.get("cancelled_codes"))
            if entry.get("cancelled") or _status_of(entry) \
                    in _CANCELLED_STATUSES:
                add(entry_name, entry.get("code"))
    return cancelled


def _verification_note(entry):
    if entry.get("verified") is True:
        return "Reload verification is recorded."
    if entry.get("verified") is False:
        return "Reload verification is still pending."
    return "Reload verification state is not recorded."


def _booked_codes(booking_doc, codes_doc, cancelled, generation):
    """Booked codes for this generation, name to code and note.

    The real early booker writes a booking slips record whose
    booked entries carry verified false while reload
    verification is pending, and a codes document whose slips
    list carries category, code, status, load link and
    generation identity. Both shapes are read here, as is the
    legacy codes dictionary. Only a booked or journaled
    status counts: ambiguous, intent, pending, failed, not
    booked, cancelled and superseded entries never render as
    booked, a code from another generation never renders
    beside this board, and a cancelled or superseded code
    always wins over a booked entry with the same code.
    """
    booked = {}
    for doc in (booking_doc, codes_doc):
        for name, entry in _slip_entries(doc):
            if not entry.get("code"):
                continue
            code = str(entry["code"]).strip()
            status = _status_of(entry)
            if status not in _BOOKED_STATUSES and not (
                    not status and entry.get("verified") is True):
                continue
            if entry.get("cancelled") or code.upper() in cancelled:
                continue
            if not _generation_matches(doc, entry, generation):
                continue
            booked.setdefault(
                entry.get("category") or entry.get("name")
                or name or "booked slip",
                (code, _verification_note(entry)))
    codes = (codes_doc or {}).get("codes")
    if isinstance(codes, dict) and _generation_matches(
            codes_doc, {}, generation):
        for name, code in codes.items():
            if isinstance(code, str) and code.strip() \
                    and code.strip().upper() not in cancelled:
                booked.setdefault(name, (
                    code.strip(),
                    "Reload verification state is not recorded."))
    return booked


def _text(value, fallback="Not publicly available"):
    text = str(value).strip() if value not in (None, "") else ""
    return html.escape(text or fallback)


def _write_early_report(report_path, page):
    """Write the report page through an exclusive temp inode.

    Inputs: target report path and the rendered page text. Outputs:
    none. Failure behaviour: the temp is an exclusive mkstemp inode
    in the run folder, so a planted link at the old fixed temp name
    or at the report path is never written through, and only the
    temp this run created is ever removed. Existing permission bits
    are preserved with special bits masked, a new report gets
    0o644, and a failed write removes only its own temp and
    re-raises. Page bytes are written exactly as rendered.
    """
    folder = os.path.dirname(os.path.abspath(report_path))
    try:
        st = os.lstat(report_path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp_path = tempfile.mkstemp(dir=folder,
                                    prefix=".early-report-",
                                    suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(page)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, report_path)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def build_early_report(run_dir, date):
    """Build early_report.html from the final early board.

    The checklist blocking report item counts fixture cards and
    Selection and No-bet badges against the verdicts file and
    requires the board honesty section, plus every booked code
    with its load link once booking exists. This producer renders
    exactly that evidence from early_verdicts.json and
    early_slips.json on one generation, with early_codes.json and
    early_booking.json read when they exist so a post-booking
    rerun carries the booked codes. Any failure removes a stale
    report first, so the item can never pass on another board.
    """
    run_dir = os.path.abspath(run_dir)
    report_path = os.path.join(run_dir, "early_report.html")
    try:
        verdicts_doc = _load_doc(run_dir, "early_verdicts.json")
        slips_doc = _load_doc(run_dir, "early_slips.json")
        codes_doc = _load_doc(run_dir, "early_codes.json",
                              required=False)
        booking_doc = _load_doc(run_dir, "early_booking.json",
                                required=False)
        for name, doc in (("early_verdicts.json", verdicts_doc),
                          ("early_slips.json", slips_doc)):
            if doc.get("date") and str(doc["date"]) != str(date):
                raise ValueError(
                    "%s is dated %r, not %r; a report for another "
                    "date must never satisfy this board"
                    % (name, doc["date"], date))
        generation = _generation_of(verdicts_doc,
                                    "early_verdicts.json")
        slips_generation = _generation_of(slips_doc,
                                          "early_slips.json")
        if generation != slips_generation:
            raise ValueError(
                "early verdicts generation %r does not match "
                "early slips generation %r; the report must judge "
                "one generation only"
                % (generation, slips_generation))
        verdicts = verdicts_doc.get("verdicts")
        slips = slips_doc.get("slips")
        if not isinstance(verdicts, list) or not verdicts:
            raise ValueError(
                "early_verdicts.json carries no verdict rows")
        if not isinstance(slips, list) or not slips:
            raise ValueError(
                "early_slips.json carries no slip rows")
        cancelled = _cancelled_codes(codes_doc, booking_doc)
        booked = _booked_codes(booking_doc, codes_doc, cancelled,
                               generation)
        try:
            import board_generation
            fingerprint = board_generation.board_content_fingerprint(
                verdicts_doc, slips_doc)
        except Exception:
            fingerprint = None
        fingerprint_text = (
            fingerprint["sha256"] if isinstance(fingerprint, dict)
            and fingerprint.get("sha256") else
            "unavailable; release gate composition refuses "
            "booking until the board fingerprint can be computed")
        cards = []
        selections = 0
        no_bets = 0
        for row in verdicts:
            if not isinstance(row, dict):
                raise ValueError("early verdict row is not a record")
            verdict = str(row.get("verdict") or "").strip().upper()
            if verdict == "SELECTION":
                selections += 1
                badge = "<span class='badge pick'>Selection</span>"
                market = row.get("market") or (
                    row.get("bookAs") or {}).get("market_name")
                outcome = row.get("outcome") or (
                    row.get("bookAs") or {}).get("selection_desc")
                if not market or not outcome:
                    raise ValueError(
                        "early selection for %r carries no market "
                        "or outcome; the report must not invent one"
                        % row.get("eventId"))
                pick = "%s: %s" % (_text(market), _text(outcome))
                if row.get("specifier"):
                    pick += " (%s)" % _text(row["specifier"])
                if row.get("odds") not in (None, ""):
                    pick += " at odds %s" % _text(row["odds"])
                story = row.get("rationale") or row.get("story")
            elif verdict == "NO_BET":
                no_bets += 1
                badge = "<span class='badge nobet'>No bet</span>"
                pick = "No bet"
                story = (row.get("no_bet_reason")
                         or row.get("reason")
                         or row.get("rationale"))
            else:
                raise ValueError(
                    "early verdict %r for %r is neither Selection "
                    "nor No bet; the report counts must reconcile "
                    "exactly" % (row.get("verdict"),
                                 row.get("eventId")))
            families = row.get("evaluated_families")
            family_text = ""
            if isinstance(families, dict) and families:
                family_text = (
                    "<details><summary>Market families evaluated"
                    "</summary><p>%s</p></details>"
                    % _text(", ".join(sorted(
                        str(key) for key in families))))
            cards.append(
                "<article class='fixture reveal'><h3>%s v %s</h3>"
                "%s<p>%s</p><p>Kickoff: %s</p>"
                "<p class='story-line'>Story: %s</p>%s</article>"
                % (_text(row.get("home")), _text(row.get("away")),
                   badge, pick,
                   _text(row.get("kickoff_wat")
                         or row.get("kickoff")),
                   _text(story), family_text))
        slip_rows = []
        for slip in slips:
            if not isinstance(slip, dict):
                raise ValueError("early slip row is not a record")
            legs = slip.get("legs") or []
            if not isinstance(legs, list) or any(
                    not isinstance(leg, dict) for leg in legs):
                raise ValueError(
                    "early slip %r carries malformed legs"
                    % (slip.get("name") or slip.get("category")))
            leg_text = "; ".join(
                "%s v %s: %s %s" % (
                    _text(leg.get("home")), _text(leg.get("away")),
                    _text(leg.get("market")
                          or (leg.get("bookAs") or {}).get(
                              "market_name")),
                    _text(leg.get("outcome")
                          or (leg.get("bookAs") or {}).get(
                              "selection_desc")))
                for leg in legs) or _text(
                    slip.get("empty_reason"),
                    "No leg reached this slip.")
            combined = slip.get("combined_odds")
            combined_text = (
                " Combined odds %s." % _text(combined)
                if combined not in (None, "") else "")
            slip_rows.append(
                "<li><strong>%s</strong>: %d leg(s).%s %s</li>"
                % (_text(slip.get("name") or slip.get("category"),
                         "Early slip"),
                   len(legs), combined_text, leg_text))
        if booked:
            support = (
                "Support composition: %d booked slip code(s) "
                "recorded for this early board." % len(booked))
            code_rows = "".join(
                "<li>%s: SportyBet code %s. %s "
                "<a href='https://www.sportybet.com/ng/"
                "?shareCode=%s'>Load this code</a></li>"
                % (_text(name), _text(code), _text(note),
                   html.escape(code, quote=True))
                for name, (code, note) in sorted(booked.items()))
        else:
            support = (
                "Support composition: no booked slip code is "
                "recorded yet; this report was built before "
                "booking and must be rebuilt after booking so "
                "the delivered report carries every code.")
            code_rows = "<li>No booked code yet.</li>"
        cancelled_rows = "".join(
            "<li>%s: code %s is cancelled or superseded. "
            "Do not use it.</li>"
            % (_text(name), _text(code))
            for code, name in sorted(cancelled.items()))
        page = (
            "<!DOCTYPE html>\n<html lang='en'><head>"
            "<meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width, "
            "initial-scale=1'>"
            "<title>Early board report for %s</title></head><body>"
            "<h1>Early board report for %s</h1>"
            "<p>Fixtures analysed: %d. Selections: %d. "
            "No bets: %d. Slips: %d.</p>"
            "<p>Board generation: %s.</p>"
            "<p>Board content fingerprint: %s.</p>"
            "<h2>Board honesty, eligibility and coverage</h2>"
            "<p>Every early fixture in the verdicts file is "
            "listed below with its selection or its no bet "
            "reason. Missing information is named as not "
            "publicly available and is never invented. The "
            "slips below are the final early slips the booker "
            "reads; a code appears here only after booking "
            "records it.</p>"
            "<p>%s</p>"
            "<h2>Early slips</h2><ul>%s</ul>"
            "<h2>Booked codes</h2><ul>%s</ul>%s"
            "<h2>Fixtures</h2>%s"
            "</body></html>\n"
            % (_text(date), _text(date), len(verdicts), selections,
               no_bets, len(slips), _text(generation),
               _text(fingerprint_text), _text(support),
               "".join(slip_rows), code_rows,
               ("<h2>Cancelled codes</h2><ul>%s</ul>"
                % cancelled_rows) if cancelled_rows else "",
               "".join(cards)))
        _write_early_report(report_path, page)
    except Exception:
        # A failed build removes the stale report so it can never
        # pass as this board's. Only the report is removed here;
        # the write helper removes only its own temp, and a file
        # planted at the old fixed temp name is never touched.
        try:
            os.unlink(report_path)
        except OSError:
            pass
        raise
    return {"status": "ok",
            "evidence": ("early_report.html built from the final "
                         "early board: %d fixture cards, %d "
                         "selections, %d no bets, %d slips, "
                         "generation %s"
                         % (len(verdicts), selections, no_bets,
                            len(slips), generation))}


def _early_report(run_dir, date):
    return build_early_report(run_dir, date)


def run_early_artifacts(run_dir, date):
    """Run the producers; return per-artifact status dicts.

    Each step is independent: one failure never skips the others,
    and the failure is named in the result (and, for the expected
    goals join and the census, in the artifact file itself). The
    early report runs last because the expected goals join can
    rewrite early_verdicts.json, and the report must render the
    final board bytes the pre-booking checklist fingerprints."""
    run_dir = os.path.abspath(run_dir)
    result = {}
    for key, step in (("xg_join", _xg_join),
                      ("scored_share", _scored_share),
                      ("all_fixtures", _all_fixtures),
                      ("early_report", _early_report)):
        try:
            result[key] = step(run_dir, date)
        except Exception as exc:  # named, never silent
            result[key] = {"status": "error",
                           "evidence": "%s: %s"
                           % (type(exc).__name__, exc)}
        print("early_artifacts %s: %s (%s)"
              % (key, result[key]["status"], result[key]["evidence"]))
    return result


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--date", required=True)
    ap.add_argument("--early-report-only", action="store_true",
                    help="rebuild early_report.html only, from "
                         "the final early verdicts and slips; "
                         "used after booking so the delivered "
                         "report carries every booked code, "
                         "without rerunning the expected goals "
                         "join beside a booked board")
    args = ap.parse_args(argv)
    if args.early_report_only:
        try:
            result = build_early_report(args.run_dir, args.date)
        except Exception as exc:
            print("early_artifacts early_report: error (%s: %s)"
                  % (type(exc).__name__, exc))
            return 2
        print("early_artifacts early_report: %s (%s)"
              % (result["status"], result["evidence"]))
        return 0
    result = run_early_artifacts(args.run_dir, args.date)
    # The stage itself never raises: the checklist records the
    # statuses, and the blocking report item refuses through
    # composition when the early report status is an error.
    return 0 if result else 1


if __name__ == "__main__":
    sys.exit(main())
