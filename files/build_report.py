#!/usr/bin/env python3
"""Build report.html for the daily GOAT AI run.

Reads verdicts.json, events.json, msport_comparison.json, coverage.json and
optionally codes.json from this directory. Writes report.html and slips.json
(the slip leg lists, for the booking step).

Re-run cleanly once codes.json exists: the slip-codes table picks the codes up
without any other change. The regen driver re-renders the report after booking
for exactly this reason (NE27, 2 Dec 2026). If codes.json is absent, the table
says plainly that codes are not booked yet and lists categories, legs and
combined odds only. A slip whose pool is empty but which has a code in
codes.json (e.g. Overnight, already booked by the 22:00 early pass) is
rendered as a standing-code row, never silently dropped — no legs are
fabricated for it.

Nothing here invents an odd, a code or a result. Every number comes from the
input files. Fixtures with no selection are shown as No bet with the reason.
"""

import hashlib
import html
import json
import math
import os
import re
import sys
from collections import Counter
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import slip_builder  # NE11: slip categories come from slips_config.json
import board_generation
import run_date as _run_date  # one calendar date from any run label
import booking_links  # SportyBet code + load link on delivered boards
import tomorrow_close  # BG-02 slip trimmer fields (line 340)
try:
    import slip_eligibility  # Batch B: scoped flags + eligibility report
except ImportError:
    slip_eligibility = None
try:
    import board_honesty  # Batch D: coherence/odds-age/data-line/contents
except ImportError:
    board_honesty = None
import board_presentation  # DS19: labels/EV/age/reasons/coverage
try:
    from market_register import display_market_name as _display_market_name
    from market_register import scrub_template_text as _scrub_template_text
except Exception:  # noqa: BLE001 - label fallback keeps raw name
    def _display_market_name(market, specifier=""):
        return str(market or "")
import empty_majority_gate  # shared feasible-core gate record
# No silent fallback: a missing presentation module withholds the
# board by failing the build, never renders pre-DS19 Selection
# labels. Slice D merged first in the D, A, B, C sequence, so the
# release gate is mandatory: a missing release_gates.py is a
# broken run folder and fails the build at import, fail closed.
import release_gates  # Slice D: release gate caller below
import gate_measurement_registry  # combined reports gate decisions
try:
    import coherence_gate
except Exception:
    coherence_gate = None
try:
    import data_honesty  # Batch C: rates + xG basis
except Exception:
    data_honesty = None
try:
    import market_coverage  # Batch C: per-family pricing coverage
except ImportError:
    market_coverage = None
try:
    import candidate_log  # P0-3: full offered candidate log (live)
    import edge_log  # P0-3/H3: Edge distribution on the board
except ImportError:
    candidate_log = edge_log = None

# Batch B eligibility summary_lines from the last build_slips() call,
# rendered by main(); empty when the v2 path did not run.
LAST_ELIGIBILITY_LINES = []
LAST_EMPTY_MAJORITY_GATE = None
LAST_FIXTURE_COVERAGE = None
LAST_EMPTY_SLIPS = None
LAST_FIXTURE_APPEARANCES = None
LAST_FUNNEL_CENSUS = None


def _remember_slip_board_records(built):
    """Keep board proof records the display slip list cannot carry.

    The builder computes fixture coverage, empty slip summary
    and fixture appearances. Returning only display rows dropped
    them from slips.json on 24 Dec 2026, so the checklist could
    not prove every selected fixture was covered or named.
    """
    global LAST_EMPTY_MAJORITY_GATE, LAST_FIXTURE_COVERAGE
    global LAST_EMPTY_SLIPS, LAST_FIXTURE_APPEARANCES
    global LAST_FUNNEL_CENSUS
    built = built or {}
    LAST_EMPTY_MAJORITY_GATE = next(
        (info.get("empty_majority_gate") for info in built.values()
         if isinstance(info, dict)
         and info.get("empty_majority_gate")), None)
    LAST_FIXTURE_COVERAGE = (
        (built.get("lottery_ticket") or {}).get("fixture_coverage"))
    LAST_FUNNEL_CENSUS = next(
        (info.get("funnel_census") for info in built.values()
         if isinstance(info, dict)
         and info.get("funnel_census")), None)
    try:
        LAST_EMPTY_SLIPS = slip_builder.empty_slip_summary(built)
    except Exception:
        LAST_EMPTY_SLIPS = None
    try:
        LAST_FIXTURE_APPEARANCES = (
            slip_builder._exposure_cap.fixture_appearances(built)
            if getattr(slip_builder, "_exposure_cap", None) else {})
    except Exception:
        LAST_FIXTURE_APPEARANCES = {}


def _support_composition_line(slips):
    """Plain support counts for the slip legs actually shown.

    Weak support and verifier disagreement are labels and
    ranking penalties under the approved C-plus rule. They are
    printed, never hidden, and the board is not described as
    verifier-supported when those labels are present. Counts
    can overlap because one leg can carry more than one label.
    """
    legs = []
    for slip in slips or []:
        legs.extend(slip.get("legs") or [])
    def count(label):
        return sum(1 for leg in legs
                   if label in (leg.get("gate_labels") or []))
    support_labels = {
        "audit_weakly_supported", "audit_unverifiable",
        "audit_not_supported", "verifier_labelled"}
    clean = sum(1 for leg in legs if not support_labels.intersection(
        leg.get("gate_labels") or []))
    return (
        "Support composition: %d slip leg(s) shown, %d with no "
        "support warning, %d weakly supported, %d unverifiable, "
        "%d not supported and %d verifier-labelled. Counts can "
        "overlap. Weak support lowers rank and is printed; it "
        "does not remove a leg by itself. This board is not "
        "described as verifier-supported."
        % (len(legs), clean, count("audit_weakly_supported"),
           count("audit_unverifiable"),
           count("audit_not_supported"),
           count("verifier_labelled")))

def _fixture_coverage_line(coverage):
    """Plain fixture coverage counts, or a named missing census."""
    if not isinstance(coverage, dict) or not coverage:
        return ("Fixture coverage: census missing from this "
                "report build, so coverage is not proven here.")
    selected = coverage.get("selected")
    covered = coverage.get("covered")
    uncovered = coverage.get("uncovered") or []
    reasons = coverage.get("uncovered_reasons") or {}
    reason_text = ", ".join(
        "%s %d" % (str(reason).replace("_", " "), count)
        for reason, count in sorted(reasons.items()))
    return (
        "Fixture coverage: %s of %s selected fixture(s) reach "
        "at least one slip. %d selected fixture(s) do not, each "
        "named in the coverage census with a reason%s. "
        "%s fixture(s) are No bet."
        % (covered, selected, len(uncovered),
           (" (%s)" % reason_text) if reason_text else "",
           coverage.get("no_bet")))


_REPORT_NON_CODE_FIELDS = {
    "category", "display_name", "reason", "status", "eventid",
    "event_id", "market", "outcome", "specifier", "bound_market",
    "bound_specifier", "bound_outcome", "name", "note", "text",
    "reissued_code", "new_code", "verified", "legs", "booked_legs"}


def _cancelled_entries(codes_doc):
    """Cancelled rows as (name, code, legs), precise shapes only.

    A code or old_code field, plain and comma joined strings in a
    cancelled list, category-to-code map values, code-as-key rows
    saying cancelled in any shape, a supersedes sentence, and
    superseded entry records count. Nested leg fields and other
    named data are never codes and never print in the line.
    """
    found = []

    def add(name, code, legs=None):
        parts = []
        if isinstance(code, (list, tuple)):
            for item in code:
                parts.extend(str(item or "").split(","))
        else:
            parts = str(code or "").split(",")
        for part in parts:
            part = part.strip()
            if part and all(row[1].upper() != part.upper()
                            for row in found):
                found.append((str(name or "Cancelled slip"), part,
                              legs if isinstance(legs, list) else []))

    def walk(name, value, depth=0):
        if depth > 12:
            return
        if isinstance(value, str):
            add(name, value)
        elif isinstance(value, dict):
            if value.get("code") or value.get("old_code"):
                add(value.get("display_name") or value.get("category")
                    or name,
                    value.get("code") or value.get("old_code"),
                    value.get("legs") or value.get("booked_legs"))
                return
            for key, item in value.items():
                key_text = str(key)
                if re.fullmatch(r"[A-Za-z0-9]{5,10}", key_text) and (
                        item is True
                        or (isinstance(item, str) and item.strip(
                        ).lower() in ("cancelled", "canceled",
                                      "superseded"))
                        or (isinstance(item, dict) and (
                            item.get("cancelled")
                            or str(item.get("status") or ""
                                   ).strip().lower() in (
                                       "cancelled", "canceled",
                                       "superseded")))):
                    add(name, key_text,
                        item.get("legs") or item.get("booked_legs")
                        if isinstance(item, dict) else None)
                elif isinstance(item, str):
                    if key_text.lower() not in \
                            _REPORT_NON_CODE_FIELDS and all(
                            re.fullmatch(r"[A-Za-z0-9]{5,10}",
                                         part.strip())
                            for part in item.split(",")
                            if part.strip()):
                        add(key_text, item)
                elif isinstance(item, (dict, list, tuple)):
                    if key_text.lower() not in \
                            _REPORT_NON_CODE_FIELDS:
                        walk(key_text, item, depth + 1)
        elif isinstance(value, (list, tuple)):
            for item in value:
                walk(name, item, depth + 1)

    if isinstance(codes_doc, list):
        for entry in codes_doc:
            if not isinstance(entry, dict):
                continue
            name = (entry.get("display_name")
                    or entry.get("category") or "Cancelled slip")
            walk(name, entry.get("cancelled_codes"))
            walk(name, entry.get("superseded"))
            walk(name, entry.get("superseded_entry"))
            if entry.get("cancelled") or str(
                    entry.get("status") or "").strip().lower() in (
                    "cancelled", "canceled", "superseded"):
                add(name, entry.get("code"),
                    entry.get("legs") or entry.get("booked_legs"))
    if isinstance(codes_doc, dict):
        walk("Cancelled slip", codes_doc.get("cancelled_codes"))
        walk("Superseded slip", codes_doc.get("superseded_codes"))
        supersedes = codes_doc.get("supersedes")
        if isinstance(supersedes, str):
            for code in re.findall(r"\b[A-Z0-9]{6}\b", supersedes):
                add("Superseded slip", code)
        elif supersedes is not None:
            walk("Superseded slip", supersedes)
        slips = codes_doc.get("slips") or []
        if isinstance(slips, dict):
            slips = [dict(v or {}, category=k)
                     for k, v in slips.items() if isinstance(v, dict)]
        for entry in slips:
            if not isinstance(entry, dict):
                continue
            name = (entry.get("display_name")
                    or entry.get("category") or "Cancelled slip")
            walk(name, entry.get("superseded"))
            walk(name, entry.get("superseded_entry"))
            walk(name, entry.get("superseded_entries"))
            walk(name, entry.get("cancelled_codes"))
            if entry.get("cancelled") or str(
                    entry.get("status") or "").strip().lower() in (
                    "cancelled", "canceled", "superseded"):
                add(name, entry.get("code"),
                    entry.get("legs") or entry.get("booked_legs"))
    return found


def _cancelled_codes(codes_doc):
    """Cancelled or superseded (name, code) pairs for the report."""
    return [(name, code)
            for name, code, _legs in _cancelled_entries(codes_doc)]


def _leg_set_key(legs):
    """Counted leg identity set, specifier spelling folded."""
    from collections import Counter
    keys = []
    for leg in legs or []:
        if not isinstance(leg, dict):
            return None
        specifier = leg.get("bound_specifier", leg.get("specifier"))
        if specifier is not None:
            specifier = re.sub(
                r"(\d+)\.(\d*?)0+(?=&|$)",
                lambda m: m.group(1) + (
                    "." + m.group(2) if m.group(2) else ""),
                str(specifier).strip().lower())
        keys.append((
            str(leg.get("eventId") or leg.get("event_id") or ""),
            " ".join(str(leg.get("bound_market")
                         or leg.get("market") or "").split()).lower(),
            specifier,
            str(leg.get("bound_outcome")
                or leg.get("outcome") or "").strip().lower()))
    if not keys or any(not row[0] or not row[1] or row[2] is None
                       or not row[3] for row in keys):
        return None
    return Counter(keys)


def _reissued_codes(codes_doc):
    """Proven reissues named separately from cancelled codes.

    Named only when every proof is in the document: the new code
    differs from the cancelled code, the cancelled code is actually
    declared cancelled, the row is reload-verified, and both leg
    sets are present and identical. Anything less is not named as
    a reissue, so the report never claims proof it does not hold.
    """
    found = []
    if not isinstance(codes_doc, dict):
        return found
    cancelled = {code.upper(): (name, legs)
                 for name, code, legs
                 in _cancelled_entries(codes_doc)}
    rows = codes_doc.get("reissued_codes") or []
    if isinstance(rows, dict):
        rows = [dict(v, category=k) if isinstance(v, dict)
                else {"category": k, "code": v}
                for k, v in rows.items()]
    for entry in rows:
        if not isinstance(entry, dict) or not entry.get("code"):
            continue
        if entry.get("verified") is not True:
            continue
        code = str(entry["code"]).strip()
        source = str(entry.get("reissued_from")
                     or entry.get("reissue_of") or "").strip()
        if not source or code.upper() == source.upper() \
                or source.upper() not in cancelled:
            continue
        new_key = _leg_set_key(entry.get("legs")
                               or entry.get("booked_legs"))
        old_key = _leg_set_key(cancelled[source.upper()][1])
        if new_key is None or old_key is None or new_key != old_key:
            continue
        name = (entry.get("display_name") or entry.get("category")
                or "")
        source_name = cancelled[source.upper()][0]

        def folded_category(value):
            folded = re.sub(r"[\s-]+", "_",
                            str(value or "").strip().lower())
            return {"3_odds": "three_odds"}.get(folded, folded)

        if not name or folded_category(name) != folded_category(
                source_name):
            continue
        found.append((str(name), code, source))
    return found


def _cancelled_codes_line(codes_doc, extra_docs=None):
    """Plain do-not-use line for cancelled codes, empty if none.

    Extra documents, such as the early pass codes file, contribute
    their cancelled entries to the same line, so a code cancelled
    only there is still named do not use on the main board.
    """
    cancelled = _cancelled_codes(codes_doc)
    seen = {code.upper() for _name, code in cancelled}
    for extra in extra_docs or []:
        for name, code in _cancelled_codes(extra):
            if code.upper() not in seen:
                cancelled.append((name, code))
                seen.add(code.upper())
    reissued = _reissued_codes(codes_doc)
    if not cancelled and not reissued:
        return ""
    parts = []
    if cancelled:
        # Every entry carries its own code label, so a code
        # spelled like a shorthand word is still named as a
        # code however far into a long list it sits.
        parts.append(
            "Cancelled codes, do not use: "
            + "; ".join("%s code: %s" % pair
                        for pair in cancelled)
            + ". These codes are cancelled or superseded. Do not "
              "load them.")
    if reissued:
        parts.append(
            "Reissued and reload-verified separately: "
            + "; ".join(
                "%s code: %s (reissue of code: %s)" % row
                for row in reissued)
            + ". A reissue is a new code for the identical leg set. "
              "The cancelled code it replaces stays do not use.")
    parts.append(
        "Only the current codes on the slip cards below are for use.")
    return " ".join(parts)


def _report_exact_codes(codes, codes_raw, early_codes,
                        revised_pairs):
    """Every code the report prints, named exact and validated.

    Current codes, cancelled codes, reissued codes and
    their sources, early pass codes current and cancelled,
    and revised board morning codes all print on the reader
    surface. A code shape alone cannot tell a lower case
    code from a shorthand word, so the producer names each
    one. Only validated booking code shapes count, so a
    stray recorded string can never mask shorthand. A
    cancelled code the reader cannot identify exactly is
    a code the reader might still place.
    """
    parts = []

    def add(value):
        if isinstance(value, str) and value:
            parts.extend(booking_links.split_codes(value))

    if isinstance(codes, dict):
        for code in codes.values():
            add(code)
    for doc in (codes_raw, early_codes):
        if isinstance(doc, dict):
            doc_codes = doc.get("codes")
            if isinstance(doc_codes, dict):
                for code in doc_codes.values():
                    add(code)
            for slip in doc.get("slips") or []:
                if isinstance(slip, dict):
                    add(slip.get("code"))
        for _name, code in _cancelled_codes(doc):
            add(code)
    for _name, code, source in _reissued_codes(codes_raw):
        add(code)
        add(source)
    for _name, code in revised_pairs or []:
        add(code)
    exact = []
    for part in parts:
        try:
            exact.append(booking_links.validate_share_code(part))
        except ValueError:
            continue
    return exact


def _cancelled_codes_html(codes_doc, extra_docs=None):
    """Short reader note plus the full do-not-use list in a
    closed details element, so fifty-five cancelled codes do
    not read as one scattered visible block. Every code is
    still named in the report."""
    line = _cancelled_codes_line(codes_doc, extra_docs)
    if not line:
        return ""
    return ("<p class=\"lede\"><b>Cancelled codes from earlier "
            "bookings today are do not use. Only the current "
            "codes on the slip cards below are for use.</b></p>"
            "<details><summary>Cancelled codes, do not use "
            "(full list)</summary><p>" + esc(line) + "</p>"
            "</details>")


def remaining_fixtures_banner_html(slips, gate_record):
    """Reader label for a declared remaining-fixtures board.

    The board type was declared before building. Impossible core
    categories are recomputed from the frozen lawful pool and
    named with their proof. An empty 3 odds slip makes no Free
    Trial claim and does not use the one-time reveal.
    """
    if not isinstance(gate_record, dict) or \
            gate_record.get("board_type") != "remaining-fixtures":
        return ""
    result = empty_majority_gate.assess({
        "board_type": "remaining-fixtures",
        "empty_majority_gate": gate_record,
        "slips": slips or [],
    }, stage="prebooking")
    impossible = result.get("impossible_core") or {}
    impossible_text = "; ".join(
        "%s, %s" % (name, proof)
        for name, proof in impossible.items()) or "none"
    three_odds_empty = (
        "three_odds" in impossible
        or "three_odds" in (result.get("empty_core") or []))
    trial_text = (
        " The 3 odds slip is empty, so this board makes no "
        "Free Trial claim and the one-time Free Trial reveal "
        "is not used." if three_odds_empty else "")
    return (
        "<section class=\"panel\"><h2>Remaining fixtures board</h2>"
        "<p>This board was declared as remaining fixtures before "
        "the slips were built. It is not judged as a full main "
        "board. The impossible core categories are %s.%s</p>"
        "</section>" % (html.escape(impossible_text), trial_text))
try:
    import p2_joint_xg as _p2  # P2 joint honesty + xG-fallback labels
except Exception:
    _p2 = None
try:
    import calibration_freeze  # D-19: frozen calibration map + board line
except ImportError:  # run folder without the module synced yet — the
    calibration_freeze = None  # board falls back to reading the file directly


def _newest_frozen_path(run_dir):
    """Newest frozen calibration file by its dated filename."""
    import glob
    found = glob.glob(os.path.join(run_dir,
                                   "calibration_frozen_*.json"))
    return max(found, key=os.path.basename) if found else None


def _calibration_line_html(run_dir):
    """D-19 calibration line for the board header.

    Fitted map: sample size and Brier score, freeze time and table
    hash — the map was frozen before the day's price scrape, so
    today's prices cannot change the model chances. When the module
    is unavailable the frozen file is read directly; when nothing is
    frozen the line says so plainly instead of inventing numbers.
    The validator (validate_board.py) is the enforcing gate; this line
    is the publication.
    """
    line = None
    if calibration_freeze is not None:
        try:
            line = calibration_freeze.calibration_line(run_dir)
        except Exception:
            line = None
    if line is None:
        newest = _newest_frozen_path(run_dir)
        if newest:
            try:
                with open(newest, encoding="utf-8") as f:
                    snap = json.load(f)
                fit = snap.get("fit") or {}
                n = fit.get("fit_n")
                n_txt = ("n=%s settled picks" % (format(n, ","),) if n
                         else "fit sample size not recorded")
                brier = fit.get("brier_fitted")
                brier_txt = ("Brier %.4f" % (brier,) if brier is not None
                             else "Brier not recorded")
                held = fit.get("held_out_n")
                held_txt = (" (held-out n=%s)" % (format(held, ","),)
                            if held else "")
                sha = (snap.get("table_sha256") or "")[:12]
                line = ("Calibration: %s, fitted on settled history only, "
                        "frozen %s (table %s). Fit: %s%s, %s. Today's "
                        "prices cannot change the model chances — the map "
                        "was frozen before the price scrape."
                        % (snap.get("map"), snap.get("frozen_at_wat"), sha,
                           n_txt, held_txt, brier_txt))
            except (OSError, ValueError):
                line = None
        if line is None:
            line = ("Calibration: NOT FROZEN — no calibration_frozen file "
                    "in the run folder, so this board cannot prove its "
                    "calibration map was frozen before the price scrape.")
    return "<p class=\"sub\">%s</p>" % esc(line)


def _information_test_html(run_dir):
    """P0-2 incremental-information panel for the board header.

    Reads information_test.json (written by information_test.py via
    morning scoring) from the run folder.  Publishes w-hat vs the
    de-vigged close, paired Brier/log-loss diffs, per-tier CLV
    coverage and the claims-narrowing line for each tier.  Absent or
    unreadable file: the panel says so plainly, never invents numbers.
    """
    path = os.path.join(run_dir, "information_test.json")
    try:
        with open(path, encoding="utf-8") as f:
            rep = json.load(f)
        o = rep["overall"]
    except (OSError, ValueError, KeyError, TypeError):
        return ("<p class=\"sub\">Information test: not yet "
                "published for this board \u2014 no "
                "information_test.json in the run folder.</p>")

    def ci(v):
        try:
            return "[%.3f, %.3f]" % (float(v[0]), float(v[1]))
        except (TypeError, ValueError, IndexError):
            return "not available"

    def num(v, nd=3):
        return ("not available" if v is None
                else "%.*f" % (nd, float(v)))

    tier_names = {"top5": "top five leagues",
                  "mid": "middle leagues",
                  "obscure": "less covered leagues"}
    rows = []
    for tier in ("top5", "mid", "obscure"):
        b = (rep.get("by_tier") or {}).get(tier) or {}
        if not b.get("n"):
            rows.append(
                "<tr><td>%s</td><td>0</td><td colspan=\"5\">"
                "no resolved picks with a closing price after "
                "the bookmaker margin was removed</td></tr>"
                % tier_names[tier])
            continue
        rows.append(
            "<tr><td>%s</td><td>%s</td><td>%s %s</td><td>%s %s</td>"
            "<td>%s</td><td>%s</td><td>%s</td></tr>" % (
                tier_names[tier], b["n"], num(b.get("w_hat")),
                ci(b.get("w_ci")),
                num(b.get("brier_diff"), 4), ci(b.get("brier_diff_ci")),
                num(b.get("logloss_diff"), 4),
                num((rep.get("clv_coverage_decisive_by_tier") or {})
                    .get(tier, b.get("clv_coverage"))),
                num(b.get("clv_mean_log"), 4)))
    claims = "".join(
        "<li>%s</li>" % esc(t)
        for t in (rep.get("claims_recommendation") or {}).values())
    bars = rep.get("r12_bars") or {}
    return (
        "<div class=\"postmortem\"><h3>Information test: do we "
        "know anything the closing price does not?</h3>"
        "<p>Resolved picks with a closing price after the "
        "bookmaker margin was removed: %s over %s days. "
        "Learned engine weight %s, 95 percent confidence "
        "interval %s, earlier fit %s. Paired Brier difference, "
        "engine minus market, %s, confidence interval %s. "
        "Log loss difference %s, confidence interval %s. "
        "A negative difference favours the engine. Sample size "
        "requirements, at least 7 scored days and at least "
        "3,000 paired picks: days requirement %s, picks "
        "requirement %s. Until both are met this panel is a "
        "measurement, and claims are narrowed to what it "
        "proves.</p>"
        "<table><tr><th>League tier</th><th>Resolved picks</th>"
        "<th>Learned engine weight and confidence interval</th>"
        "<th>Brier difference and confidence interval</th>"
        "<th>Log loss difference</th>"
        "<th>Closing line value coverage, decisive picks</th><th>Closing line value mean, log scale</th></tr>%s</table>"
        "<ul>%s</ul></div>" % (
            rep.get("n_primary"), rep.get("days_primary"),
            num(o.get("w_hat")), ci(o.get("w_ci")),
            num(o.get("w_hat_prior")), num(o.get("brier_diff"), 4),
            ci(o.get("brier_diff_ci")), num(o.get("logloss_diff"), 4),
            ci(o.get("logloss_diff_ci")),
            "met" if bars.get("days_met") else "not met",
            "met" if bars.get("picks_met") else "not met",
            "".join(rows), claims))


BASE = os.path.dirname(os.path.abspath(__file__))
ARNETT_ID = "sr:match:74695564"  # 02:00 WAT, kicks off before the 06:00 delivery
SRL_MARKER = "Srl"
# Checklist badge colours. The authoritative map lives in run_checklist.py
# and travels in checklist.json as badge_colours; this dict is only the
# fallback for checklists written before the fix.
BADGE = {"PASS": "#1a7f37", "FAIL": "#cf222e", "WARN": "#9a6700",
         "PENDING": "#57606a", "N/A": "#57606a"}


def parse_run_date(value):
    """Calendar date from a run label like 2026-12-23-fresh.

    Fresh and revised run folders carry a suffix after the date.
    The weekday must still compute from the date itself, never
    crash the report after the release gate has passed.
    """
    return datetime.strptime(
        _run_date.calendar_date(value) or "2026-12-01", "%Y-%m-%d")


def load(name, default=None):
    path = os.path.join(BASE, name)
    if not os.path.exists(path):
        return default
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError, ValueError):
        # A corrupt input file is not an absent one: return the default so
        # the caller can say so plainly instead of crashing the 06:00 build.
        return default


def esc(x):
    return html.escape("" if x is None else str(x), quote=True)


# Visible prose longer than this is internal detail, not a reader
# note. The postbooking quality gate fails a visible block over
# 900 characters, so long evidence renders as a short visible
# prefix with the full text in a closed details element. Nothing
# is dropped: the reader can open the details and read it all.
EVIDENCE_VISIBLE_LIMIT = 400


def evidence_cell(text):
    """Checklist evidence cell: short text visible, long text
    behind a closed details element with a visible prefix."""
    text = "" if text is None else str(text)
    if len(text) <= EVIDENCE_VISIBLE_LIMIT:
        return esc(text) if text else "—"
    prefix = text[:EVIDENCE_VISIBLE_LIMIT].rsplit(" ", 1)[0]
    return (esc(prefix) + "… "
            "<details><summary>Full evidence</summary>"
            + esc(text) + "</details>")


def details_block(title, text):
    """A titled internal-detail block, closed by default, so a
    long audit text never prints as scattered visible prose."""
    return ("<h3>%s</h3><details><summary>Full %s detail</summary>"
            "<pre>%s</pre></details>"
            % (esc(title), esc(title.lower()), esc(text)))


def push_split_text(v):
    """Win/push/lose split for push markets (F-351), else ''.

    Headline confidence is the true win probability; the push
    (refund) share is printed beside it, never folded into it."""
    if coherence_gate is None or not isinstance(v, dict):
        return ""
    split = coherence_gate.push_split(v)
    if not split or not split["push"]:
        return ""
    return ("win %.1f%%, push %.1f%%, lose %.1f%%"
            % (split["win"], split["push"], split["lose"]))


def _finite_number(value):
    """A finite float from a recorded number, else None.

    Recorded rows are data, not trusted copy. A bool, a non
    number, NaN, or an infinity is not a price or a chance and
    must never print as one (lane 4895).
    """
    if type(value) not in (int, float, str):
        return None
    try:
        number = float(value)
    except Exception:
        return None
    return number if math.isfinite(number) else None


def fmt_odds(o):
    number = _finite_number(o)
    return f"{number:.2f}" if number is not None else "—"


def fmt_edge(e):
    number = _finite_number(e)
    return f"{number:+.1f}" if number is not None else "—"


def fmt_hitrate(p):
    """Engine-estimated hit rate from a product of confidences (0..1)."""
    number = _finite_number(p)
    if number is None or number > 1 or number < 0:
        return "—"
    if number <= 0:
        return "<0.01%"
    if number >= 0.01:
        return f"{number * 100:.1f}%"
    return "<0.01%"


def fmt_combined(o):
    number = _finite_number(o)
    if number is None or number <= 0:
        return "—"
    if number >= 1000:
        return f"{number:,.2f}"
    return f"{number:.2f}"


def kickoff_hour(v):
    try:
        return int(v.get("kickoff_wat", "")[11:13])
    except (TypeError, ValueError):
        return 99


def _story_no_bet_reason(sv):
    """Human-readable reason for a story no-bet verdict (B13 fix).
    The code is the selector's structured no_bet_reason_code; an
    unknown code is rendered as-is, never invented."""
    return {
        "no_markets": "no story markets offered",
        "data_void": "no eligible story market",
    }.get(sv.get("no_bet_reason_code") or "",
          sv.get("no_bet_reason_code") or "no story pick")


def render_story_line(sv):
    """B1 story line for one fixture card. ``sv`` is the story verdict
    for the fixture (story_verdicts.json) or None. Returns "" when there
    is no story verdict (v3-only board). A story no-bet renders an
    explicit "Story: no bet" line -- never "" -- so every rendered
    fixture card carries exactly one story line and the checklist's
    per-card count stays exact (B13 fix, 2 Dec 2026: the 2 Dec regen
    board has 161 fixtures but only 160 story lines because the one
    story no-bet card rendered nothing). Shows: story, market + line +
    odds, final_p, mu_total, the distance -> selected line, and the
    pivot record when pivoted."""
    if not isinstance(sv, dict):
        return ""
    if sv.get("no_bet"):
        reason = _story_no_bet_reason(sv)
        parts = ["Story: <b>no bet</b>", esc(reason)]
        if sv.get("thin_data"):
            parts.append("<span class='badge flag'>thin data</span>")
        return "<p class='story-line'>%s</p>" % " &middot; ".join(parts)
    sel = sv.get("selection") or {}
    if not sel:
        return ""
    parts = [f"Story: <b>{esc(sv.get('story') or '?')}</b>",
             f"{esc(_display_market_name(sel.get('market'), sel.get('specifier')))}"
             + (f" {sel.get('line')}" if sel.get("line") is not None else "")
             + f" @ <b>{fmt_odds(sel.get('odds'))}</b>",
             f"final_p {sel.get('final_p'):.0%}" if isinstance(sel.get("final_p"), (int, float)) else "",
             f"&mu; {sv.get('mu_total'):.2f}" if isinstance(sv.get("mu_total"), (int, float)) else ""]
    if sel.get("line_distance") is not None and sel.get("line_selected") is not None:
        parts.append(f"distance {sel.get('line_distance')} &rarr; selected {sel.get('line_selected')}")
    if sv.get("pivoted"):
        rec = sv.get("pivot_record") or {}
        parts.append(f"pivoted from {esc(rec.get('original_story') or '?')} "
                     f"(cushion {rec.get('cushion')}, edge +{rec.get('edge_pts')})")
    if sv.get("fallback"):
        parts.append("<span class='badge flag'>v3 fallback</span>")
    if sv.get("thin_data"):
        parts.append("<span class='badge flag'>thin data</span>")
    text = " &middot; ".join(p for p in parts if p)
    return f"<p class='story-line'>{text}</p>"


def render_two_picks(v):
    """Slice 8 two-picks block for one fixture: first pick and the
    story-aligned runner-up, each with confidence, odds and EV, why
    the first won, and the runner-up gate state. Reads the stamped
    verdict["two_picks"]; older verdicts without the stamp render
    the honest no-record line instead of inventing a runner-up."""
    tp = (v or {}).get("two_picks") if isinstance(v, dict) else None
    if not isinstance(tp, dict):
        return ("<p class='two-picks'>Two picks: not recorded for "
                "this fixture on this board.</p>")

    def _line(label, pick):
        if not pick:
            return "%s: none" % label
        return ("%s: <b>%s %s</b> @ <b>%s</b> · confidence <b>%s%%</b>"
                " · value margin <b>%s points</b>"
                % (label, esc(_display_market_name(pick.get("market"), pick.get("specifier")) or "?"),
                   esc(pick.get("outcome") or ""),
                   fmt_odds(pick.get("odds")),
                   ("%.1f" % pick["confidence"]
                    if isinstance(pick.get("confidence"),
                                  (int, float)) else "—"),
                   fmt_edge(board_presentation.headline_ev(pick))))

    parts = [_line("First pick", tp.get("first"))]
    runner = tp.get("runner_up")
    if runner:
        gate = ("clean under the same gates" if runner.get("clean")
                else "gate labels: %s" % ", ".join(
                    runner.get("gate_labels") or ["labelled"]))
        parts.append(_line("Runner-up (story-aligned)", runner)
                     + " · " + esc(gate))
    else:
        parts.append("Runner-up: none (%s)"
                     % esc(tp.get("runner_up_reason")
                           or "no distinct runner-up priced"))
    parts.append("Why the first pick won: %s"
                 % esc(tp.get("why_first_won") or "not recorded"))
    parts.append("Runner-up is never auto-promoted over a standing "
                 "first pick; promotion only when the first market "
                 "is gone, the runner-up is clean under the same "
                 "gates, and its live booking price verifies.")
    return "<p class='two-picks'>%s</p>" % " · ".join(parts)


def kickoff_short(v):
    s = v.get("kickoff_wat", "")
    return s[11:16] if len(s) >= 16 else s


# ------------------------------------------------------- engine self-check
# Phase 5 (10 Dec 2026): the engine self-check block, rendered under
# each selection (plan: the check's two answers with evidence). Reads
# verdict["goal_verifier"] exactly as the folded-in engine produces
# it, plus verdict["engine_selfcheck"] for the Phase 5 fields; never
# invents a value — anything absent is rendered as "not available",
# and a verdict with no check block at all (older boards) renders the
# "not run" line instead of crashing.
# The block is visually subordinate to the selection (smaller, muted) and
# never changes the selection's own market/odds/confidence display.
# Swapped legs show the FINAL (post-swap) market as the selection — that is
# the verdict's own market/odds — and the original pick in this block.
GV_NOT_AVAILABLE = "not available"


def _gv_prob(p):
    """Probability as a percent string. Accepts a 0..1 fraction or a 0..100
    percent (the board stores percents); None/invalid -> 'not available'."""
    try:
        f = float(p)
    except (TypeError, ValueError):
        return GV_NOT_AVAILABLE
    if 0.0 <= f <= 1.0:
        f *= 100.0
    return f"{f:.1f}%"


def _gv_pts(d):
    """A points distance as plus x.x points, or not available."""
    try:
        return f"{float(d):+.1f} points"
    except (TypeError, ValueError):
        return GV_NOT_AVAILABLE


def _gv_pick(pick):
    """'Market Outcome (specifier) @ odds', or 'not available' when the
    pick dict carries no market."""
    if not isinstance(pick, dict) or not pick.get("market"):
        return GV_NOT_AVAILABLE
    s = f"{_display_market_name(pick['market'], pick.get('specifier'))} {pick.get('outcome') or ''}".strip()
    if pick.get("specifier"):
        s += f" ({pick['specifier']})"
    if pick.get("odds") is not None:
        s += f" @ {fmt_odds(pick['odds'])}"
    return s


def _gv_text(x):
    """Free-text evidence: the string itself, or 'not available' when
    absent or blank."""
    if isinstance(x, str) and x.strip():
        return x
    return GV_NOT_AVAILABLE


def render_goal_verifier(v):
    """Engine self-check block for one fixture card. ``v`` is the verdict.
    Returns the block HTML (always a string, never raises on partial data).
    Phase 5: the Phase 5 fields — tri-state outcome, missing inputs,
    M1 trigger, C2 disagreement — render as extra lines when the
    verdict carries an engine_selfcheck block."""
    gv = v.get("goal_verifier")
    head = "<div class='verifier'><p class='verifier-title'>Engine self-check</p>"
    if not isinstance(gv, dict):
        return (head + "<p>Engine self-check: not run for this board.</p></div>")
    lines = [head]
    # Phase 5 fields (present on boards built with the folded-in
    # engine; absent on older boards, which render the lines below).
    sc = v.get("engine_selfcheck") if isinstance(v, dict) else None
    if isinstance(sc, dict):
        outcome = sc.get("outcome") or GV_NOT_AVAILABLE
        lines.append(
            f"<p><b>Self-check:</b> {esc(str(outcome))}"
            + (f" — missing input(s): {esc(', '.join(sc.get('missing_inputs') or []))}"
               if sc.get("missing_inputs") else " — all inputs present")
            + (f"; M1 trigger fired: {esc(str((sc.get('m1_trigger') or {}).get('detail') or ''))}"
               if (sc.get("m1_trigger") or {}).get("fired") else "")
            + (f"; story/board views disagree (C2)"
               if sc.get("c2_disagreement") else "")
            + ".</p>")
    # (a) Story match: the story pick, match or not,
    # the distance in points, and the evidence string.
    ag = gv.get("agreement")
    if isinstance(ag, dict):
        if isinstance(ag.get("agree"), bool):
            agree_txt = "matches" if ag["agree"] else "does not match"
        else:
            agree_txt = GV_NOT_AVAILABLE
        dist = (_gv_pts(ag.get("distance_pts"))
                if ag.get("distance_pts") is not None else GV_NOT_AVAILABLE)
        lines.append(
            f"<p><b>Story match:</b> story pick "
            f"{esc(_gv_pick(ag.get('story_pick')))} — {esc(agree_txt)} "
            f"(distance {esc(dist)}). "
            f"Evidence: {esc(_gv_text(ag.get('evidence')))}</p>")
    else:
        lines.append("<p><b>Story match:</b> not available.</p>")
    # (b) Evidence audit: verdict, recomputed probability vs claimed,
    # delta, flags, and the evidence string.
    # INTEGRATION (target re-audit): on a SWAP leg the audit that judges
    # the FINAL pick is goal_verifier.swap_target_audit — the engine
    # pick's audit judges a pick that no longer ships. The claimed
    # probability below is the verdict's (final) confidence, which
    # _apply_repairs rewrote to the target's.
    au = gv.get("evidence_audit")
    audit_is_target = False
    if gv.get("action") == "SWAP" and isinstance(gv.get("swap_target_audit"), dict):
        au = gv["swap_target_audit"]
        audit_is_target = True
    if isinstance(au, dict):
        _acc_audit, _accepted, _stale = _accepted_audit(v)
        audit_txt = str(_accepted) if _accepted else GV_NOT_AVAILABLE
        if _stale:
            audit_txt += (" (stale: audit judged a different "
                          "selection; label downgraded)")
        recomputed = (_gv_prob(au.get("recomputed_prob"))
                      if au.get("recomputed_prob") is not None
                      else GV_NOT_AVAILABLE)
        claimed = (_gv_prob(v.get("confidence"))
                   if v.get("confidence") is not None else GV_NOT_AVAILABLE)
        delta = (_gv_pts(au.get("delta_pts"))
                 if au.get("delta_pts") is not None else GV_NOT_AVAILABLE)
        flags = au.get("flags")
        if isinstance(flags, list) and flags:
            flags_txt = ", ".join(str(f) for f in flags)
        elif isinstance(flags, list):
            flags_txt = "none"
        else:
            flags_txt = GV_NOT_AVAILABLE
        lines.append(
            f"<p><b>Evidence audit:</b> {esc(audit_txt)} — recomputed "
            f"{esc(recomputed)} vs claimed {esc(claimed)} "
            f"(delta {esc(delta)}). Flags: {esc(flags_txt)}. "
            f"Evidence: {esc(_gv_text(au.get('evidence')))}"
            f"{' (final pick’s audit — the swapped-to selection.)' if audit_is_target else ''}</p>")
    else:
        lines.append("<p><b>Evidence audit:</b> not available.</p>")
    # Action. KEEP prints no extra line beyond the action itself; SWAP
    # shows before -> after with the reason; KEEP_LABELLED shows the flag
    # and the reason.
    action = gv.get("action")
    if action == "KEEP":
        lines.append("<p><b>Action:</b> kept as selected.</p>")
    elif action == "SWAP":
        sw = gv.get("swap") if isinstance(gv.get("swap"), dict) else {}
        reason = _gv_text(sw.get("reason"))
        before = _gv_pick(sw)
        after = _gv_pick({"market": v.get("market"), "outcome": v.get("outcome"),
                          "odds": v.get("odds"), "specifier": v.get("specifier")})
        if before != GV_NOT_AVAILABLE and before == after:
            # The swap record duplicates the final selection, so it
            # describes the replacement rather than the original. Show it
            # as the swap target and say the original is not available,
            # instead of printing a before -> after line that goes nowhere.
            lines.append(
                f"<p><b>Action:</b> swapped to {esc(after)} — {esc(reason)}. "
                f"Original pick: not available.</p>")
        else:
            lines.append(
                f"<p><b>Action:</b> swapped: {esc(before)} &rarr; {esc(after)} — "
                f"{esc(reason)}</p>")
    elif action == "KEEP_LABELLED":
        flags = au.get("flags") if isinstance(au, dict) else None
        if isinstance(flags, list) and flags:
            flags_txt = ", ".join(str(f) for f in flags)
        elif isinstance(flags, list):
            flags_txt = "none"
        else:
            flags_txt = GV_NOT_AVAILABLE
        reason = _gv_text(au.get("evidence")) if isinstance(au, dict) else GV_NOT_AVAILABLE
        lines.append(
            f"<p><b>Action:</b> kept with flag: {esc(flags_txt)} — {esc(reason)}</p>")
    elif action:
        lines.append(f"<p><b>Action:</b> {esc(str(action))}.</p>")
    else:
        lines.append(f"<p><b>Action:</b> {GV_NOT_AVAILABLE}.</p>")
    lines.append("</div>")
    return "".join(lines)


# ------------------------------------------------------- LLM check (Phase 6)
# Phase 6 (story-first rebuild, 10 Dec 2026): one LLM-check line on the
# evidence, never a verdict of its own. Reads verdict["llm_check"]
# exactly as files/llm_check.py records it; never invents a value.
# No record (flag OFF, old boards) -> "" so the board is
# byte-identical. A check that did not run for any reason (not
# configured, timed out, unavailable, unusable, budget exhausted)
# renders "LLM check did not run" + the reason — the board never
# silently pretends the check ran. A check that ran renders keep /
# change-taken / change-declined with the reason.
def render_llm_check_line(v):
    rec = v.get("llm_check")
    if not isinstance(rec, dict):
        return ""
    status = rec.get("status")
    if status in ("not_run", "timed_out", "unavailable", "unusable"):
        reason = rec.get("reason") or ""
        text = "LLM check did not run"
        if reason:
            text += " (%s)" % esc(reason)
        return "<p class='llm-check-line'>%s</p>" % text
    if status != "ran":
        return ""
    if rec.get("recommendation") == "keep":
        return "<p class='llm-check-line'>LLM check: keep</p>"
    if rec.get("recommendation") == "modify":
        target = "%s %s" % (rec.get("recommended_market") or "?",
                            rec.get("recommended_outcome") or "")
        target = target.strip()
        if rec.get("taken"):
            return ("<p class='llm-check-line'>LLM check: change to %s "
                    "&mdash; taken</p>" % esc(target))
        reason = rec.get("decline_reason") or rec.get("reason") or ""
        text = ("LLM check: change to %s &mdash; declined" % esc(target))
        if reason:
            text += " (%s)" % esc(reason)
        return "<p class='llm-check-line'>%s</p>" % text
    return ""


def time_block(hour):
    if hour < 6:
        return ("early", "Early, 00:00 to 06:00 Nigerian time")
    if hour < 12:
        return ("morning", "Morning, 06:00 to 12:00 Nigerian time")
    if hour < 18:
        return ("afternoon", "Afternoon, 12:00 to 18:00 Nigerian time")
    return ("evening", "Evening, 18:00 to 23:59 Nigerian time")


# ---------------------------------------------------------------- slips
def _slips_config():
    """Resolve the slips config: next to this file, else live-files."""
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "slips_config.json")
    live = os.path.expanduser(
        "~/workspace/goals/daily-oracle-report-pipeline/files/slips_config.json")
    return here if os.path.exists(here) else live


def _tier1_inputs(run_dir, as_of):
    """Resolve the Tier 1 calibrated-pool inputs from a run folder.

    Returns (enrichment, stakes_parsed_path, stakes_as_of, team_mapping)
    for slip_builder.build_slips. Every input is fail-open: a missing or
    corrupt file means that input is None and the pool degrades with a
    note (league-mean ratings / stakes fail-open) instead of crashing
    the 06:00 build. The stakes path is only passed when as_of is a real
    run date — label_board with as_of="" would build empty tables.
    """
    enrichment = None
    enr_path = os.path.join(run_dir, "enrichment_v2.json")
    if os.path.exists(enr_path):
        try:
            with open(enr_path, encoding="utf-8") as f:
                enrichment = json.load(f)
        except (json.JSONDecodeError, OSError, ValueError):
            enrichment = None
    stakes_parsed_path = None
    stakes_as_of = None
    team_mapping = None
    if as_of:
        parsed_path = os.path.join(run_dir, "football_data", "parsed.json")
        if os.path.exists(parsed_path):
            stakes_parsed_path = parsed_path
            stakes_as_of = as_of
            tm_path = os.path.join(run_dir, "football_data",
                                   "team_mapping.json")
            if os.path.exists(tm_path):
                try:
                    with open(tm_path, encoding="utf-8") as f:
                        team_mapping = json.load(f)
                except (json.JSONDecodeError, OSError, ValueError):
                    team_mapping = None
    return enrichment, stakes_parsed_path, stakes_as_of, team_mapping


# The full-leg object shape for slips.json, taken from the Overnight
# slip's 6 legs (the 22:00 early pass preserved them as objects while
# the other 9 slips were stripped to bare eventId strings — defect 2,
# 4 Dec 2026). Every slip now emits this shape so no consumer has to
# join back to verdicts by eventId. Fields are read off the leg dict
# itself (verdict or synthetic leg); a field the leg does not carry
# reads None and is never invented — that is the case for exactly two
# fields on the 5 synthetic three_odds legs: market_family and
# raw_edge do not exist for a synthetic Over 1.5 line (the leg is a
# line, not a selection; its own numbers live in its confidence /
# value_edge / over25_* fields on the leg, which this projection
# deliberately does not copy — the template is the contract).
_LEG_FIELDS = (
    "away", "combined_score", "confidence", "eventId", "home",
    "kickoff_wat", "league", "market", "market_family", "market_id",
    "odds", "outcome", "p_model_pct", "pivoted", "raw_edge", "raw_prob",
    "sourced_from", "specifier", "thin_data",
    "engine_origin", "goat_probability", "oracle_probability",
    "agreement_gap", "agreement_stamped", "chosen_engine",
    # Best 40 rank proof rides into slips.json, 2 Jan 2027, so
    # slip-build verifies the named rank order from the file
    # alone, mirroring slip_builder.LEG_FIELDS.
    "probability", "data_tier", "story_family", "story_strength",
    "story_strength_percentile", "p_stats", "delta_p", "edge",
    "weaker_probability", "mean_probability",
    # Rank verification fields (11 Dec fresh-board checklist): the
    # leg's OWN calibrated edge / c_hat / bookAs must ride into
    # slips.json — family best-line and Tier 1 synthetic legs are
    # alternative-market legs whose edge differs from the verdict's
    # final-selection value_edge, so dropping these made slip-build
    # verify the wrong number and fail a correctly ranked slip.
    "value_edge", "c_hat", "confidence_calibrated", "ev_value", "p_push", "p_draw",
    # Rank inputs ride on the leg: implied_prob feeds the EV lower
    # bound in the rank key; dropping it made the checklist fill
    # the verdict's implied price and recompute a different order
    # than the builder sorted by (16 Dec slip-build, 9 slips).
    "implied_prob", "p_push_pct", "gate_labels",
    "bookAs", "level", "score_breakdown",
    # F5b: the sharp edge record + the report-only flag ride on the
    # leg into slips.json (absent legs carry None, as every other
    # optional field does).
    "sharp_edge", "flag_for_review", "flag_reasons",
    # D-23: the story conviction tuple rides on the leg into
    # slips.json the same way, so the board shows why the 100-odds
    # and 1000-odds slips are ordered as they are (absent legs carry
    # None — a leg with no story verdict has no conviction).
    "story_conviction",
    # Family best-line legs: the exact bookAs triple + calibrated
    # edge ride into slips.json so the booker/validator/checklist
    # judge the leg that was built, not the final selection.
    "bookAs", "value_edge", "score_breakdown", "level",
    # R31 parity record rides into slips.json (15 Dec Torquay).
    "parity",
    # F-351: penalty ranking auditable from slips.json alone.
    "ranking_penalty_pts", "combined_score_labelled",
    # F-354: haircut ranking edge auditable from slips.json alone.
    "ranking_edge", "family_haircut",
    # P2-2: xG basis for separate calibration.
    "xg_kind", "xg_bucket",
    # Audit live (14 Dec 2026): lower-bound ranking input + ladder.
    "lb_chance", "lb_ev", "lb_rank_score", "live_rank_score",
    # lb_basis names the lb_ev basis (push included, issue 454);
    # dropping it failed R31 on every shipped push leg and
    # double-counted push in the clean gate (17 Dec 2026).
    "lb_sd", "lb_shrink_weight", "lb_basis",
    "cal_rung", "cal_family_n", "cal_applied",
    # Slice 6: direction + market-shrunk claim (mirror slip_builder).
    "side", "favourite_side", "opposite_favourite", "plus_line",
    "confidence_market_shrunk_pct", "calibration_effective_w",
    "calibration_claim", "calibration_printed",
    # 16 Dec 2026 slip-build FAIL: doctrine EV rank inputs and
    # the leg's own gate labels (mirror slip_builder.LEG_FIELDS).
    "implied_prob", "p_fair_live", "p_win_pct", "p_lose_pct",
    "p_push_pct", "gate_labels",
    # Option A fence (17 Dec 2026): story proof rides on the leg,
    # or the booker fence fails every projected leg closed.
    "story_exact_match", "story_aligned_fallthrough",
    "story_pick", "story_disagrees",
    # Exact-leg audit and odds age must ride into slips.json.
    # Dropping them made the booker release gate drop every
    # audit-clean slip leg as audit_missing/odds_age_missing and
    # backfill repeated legs (20 Dec 2026 booking).
    "goal_verifier", "engine_selfcheck", "evidence_verdict",
    "evidence_audit_accepted_verdict", "evidence_audit_stale",
    "odds_age_hours", "odds_retrieved_at", "odds_snapshot_id",
    "evaluated_not_selected", "confidence_basis",
    "claimed_raw_edge_pts", "board_pick", "slip_leg",
    "alt_reason", "is_alt", "speculative",
    "speculative_labels", "corners_lambda",
    "arbiter_final", "lower_bound_ev",
    "signed_final_lottery_only",
    "signed_final_lottery_only_analysed_lb_ev",
    "signed_final_lottery_only_identity",
    "signed_final_lottery_only_lb_basis",
    "signed_final_lottery_only_p_push",
)


def _leg_object(v):
    """One slip leg as a full object in the Overnight shape."""
    out = {k: v.get(k) for k in _LEG_FIELDS}
    if out.get("xg_bucket") is None and _p2 is not None:
        out["xg_bucket"] = _p2.xg_bucket(v)
    try:
        out["ranking_edge"] = slip_builder.haircut_ranking_edge(v)
    except Exception:
        out["ranking_edge"] = None
    if not isinstance(out.get("family_haircut"), dict):
        try:
            out["family_haircut"] = {
                "pts": slip_builder.haircut_pts(v)}
        except Exception:
            out["family_haircut"] = {"pts": 0.0}
    # Below-floor stamps ride on every shipped leg so the label
    # is auditable from slips.json alone (24 Dec 2026: the
    # Singles Basket shipped below-floor legs with no stamp and
    # no face label, and the validator failed the board).
    try:
        import leg_parity as _lp
        _probe = dict(v)
        _lp.ensure_lb_fields(_probe)
        out["below_clean_floor"] = bool(_lp.below_clean_floor(_probe))
        out["clean_floor_penalty_pts"] = _lp.clean_floor_penalty_pts(
            _probe)
    except Exception:
        out["below_clean_floor"] = bool(v.get("below_clean_floor"))
        out["clean_floor_penalty_pts"] = v.get(
            "clean_floor_penalty_pts")
    # F-351: always populate the penalty fields (computed when the
    # leg does not carry them), mirroring slip_builder.leg_object.
    if out.get("ranking_penalty_pts") is None:
        try:
            out["ranking_penalty_pts"] = slip_builder.penalty_pts(v)
        except Exception:
            out["ranking_penalty_pts"] = 25.0 * len(
                v.get("gate_labels") or [])
    if out.get("combined_score_labelled") is None:
        combined = v.get("combined_score")
        out["combined_score_labelled"] = (
            round(float(combined) - out["ranking_penalty_pts"], 2)
            if isinstance(combined, (int, float))
            and not isinstance(combined, bool) else None)
    return out


def _sharp_flag_suffix(v):
    """Board-visible marker for a leg flagged on sharp edge (F5b).

    Only a sharp-edge flag reason produces the marker -- a leg
    flagged for another reason (merge citation, story) keeps its
    existing rendering and is not relabelled as a sharp flag."""
    reasons = v.get("flag_reasons") or []
    sharp = [r for r in reasons
             if isinstance(r, str) and r.startswith("sharp_edge:")]
    if not sharp:
        return ""
    return " [%s -- flagged for review]" % sharp[0].split(" (")[0]


def build_slips(verdicts, data, config_path=None, codes=None, events=None,
                run_dir=None, sharp_closes=None, story_verdicts=None,
                regen_time=None, board_type="main"):
    """Build the report's slip table from the slips config (NE11).

    Leg lists come from slip_builder.build_slips() — the config is the
    only source of category definitions (names, rank keys, max legs,
    market filters, time windows). This function keeps only the display
    concerns: combined odds / hit-rate computation, the qualified-count
    notes, ladder-leg marking, and the 50-leg site-cap split in add().
    ``events`` (3 Dec 2026) is the events inventory for the three_odds
    calibrated pool — passed through to slip_builder; None means
    three_odds builds empty. ``run_dir`` (default BASE) is where the
    Tier 1 inputs live (enrichment_v2.json, football_data/parsed.json,
    football_data/team_mapping.json); the run date for the stakes
    as-of comes from ``data`` ("date") or the run-dir name, and every
    missing input fails open (see _tier1_inputs). ``sharp_closes``
    (F5b, optional): {eventId: sharp_close} passed through to
    slip_builder.build_slips -- with None the sharp edge is inert and
    no leg is annotated or flagged. ``story_verdicts`` (D-23,
    optional): the story selector's verdicts — a {eventId:
    story-verdict} dict (as main() builds it from
    story_verdicts.json), a {"verdicts": [...]} doc, a bare list, or
    a path — passed through to slip_builder.build_slips so the
    100-odds and 1000-odds slips rank by story conviction; with None
    they fall back to combined-score order, recorded on the slip.

    NE27: codes is the booked display-name -> code map from codes.json
    (the CURRENT board's codes, as main() loads them from
    BASE/codes.json). D-21: the key is the ACHIEVED name when an
    odds-target slip fell short ("99.59 odds", not "100 odds").
    A slip whose pool is empty but which has a code is rendered as a
    standing-code row (legs [], combined/hit None, standing_code True)
    instead of being dropped — the code was already booked (e.g. the
    Overnight slip, booked by the 22:00 early pass) and the report must
    show it. main() filters standing rows out of the slips.json it
    writes, so the verifier and checklist never see a 0-leg slip.
    """
    cfg = slip_builder.load_config(config_path or _slips_config())
    run_dir = run_dir or BASE
    as_of = None
    if isinstance(data, dict):
        as_of = data.get("date")
    if not as_of:
        base = os.path.basename(os.path.normpath(run_dir))
        try:
            datetime.strptime(base, "%Y-%m-%d")
            as_of = base
        except ValueError:
            as_of = None
    enrichment, stakes_parsed_path, stakes_as_of, team_mapping = \
        _tier1_inputs(run_dir, as_of)
    # P2-1: measured day-effect when the nightly fit file is present
    # (p2_joint_xg.py CLI writes it); otherwise interim rho, labelled.
    _day_effect = None
    for _cand in (os.path.join(run_dir, "p2_day_effect.json"),
                  os.path.join(BASE, "p2_day_effect.json")):
        try:
            with open(_cand) as _fh:
                _doc = json.load(_fh)
            _day_effect = _doc.get("day_effect", _doc)
            break
        except Exception:
            continue
    _build_kwargs = dict(run_dir=run_dir, day_effect=_day_effect,
        regen_time=regen_time,
        exclude_event_ids={ARNETT_ID},
        events=events, enrichment=enrichment,
        stakes_parsed_path=stakes_parsed_path,
        stakes_as_of=stakes_as_of,
        team_mapping=team_mapping,
        sharp_closes=sharp_closes,
        story_verdicts=story_verdicts, board_type=board_type)
    global LAST_ELIGIBILITY_LINES, LAST_EMPTY_MAJORITY_GATE
    if slip_eligibility is not None:
        # Batch B: scoped verifier flags + data-rich route; the
        # eligibility summary_lines render in ad_wiring_section().
        built, _elig_report = slip_eligibility.build_slips_v2(
            verdicts, data, cfg, **_build_kwargs)
        LAST_ELIGIBILITY_LINES = list(
            _elig_report.get("summary_lines") or [])
    else:
        LAST_ELIGIBILITY_LINES = []
        built = slip_builder.build_slips(verdicts, data, cfg,
                                         **_build_kwargs)
    _remember_slip_board_records(built)
    display = slip_builder.display_map(cfg)
    byid = {v["eventId"]: v for v in verdicts}
    slips = []

    _NA = object()

    # 50-leg cap: Bookie cannot load more than 50 legs on a slip (the E3
    # API accepts larger slips, so the cap bites at load time, not creation).
    # Any slip over 50 legs is split into sequential parts of <=50 legs,
    # each part booked and coded separately.
    MAX_LEGS_PER_SLIP = 50

    def add(name, legs, note="", combined_override=_NA, hit_override=_NA,
            mark_ladder=False, category=None, empty_reason=None,
            pool_counts=None, info_extra=None, metrics_line=None):
        # D-21: ``name`` is the user-facing display name (the achieved
        # name when an odds-target slip fell short); ``category`` is
        # the stable internal name, carried so slips.json can record
        # both and downstream consumers never re-derive the mapping.
        legs = list(legs)

        def _floor_note(note_text, label_legs):
            # The report row is a shipped surface: its below
            # floor label restamps from the projected legs and
            # binds to the shipped name, suffix and split part
            # included. A label bound to the base name failed
            # Halves 10 (6 legs), Singles Basket (separate
            # codes) and Lottery ticket (21 legs) on
            # 25 December 2026 although every count was right.
            try:
                import leg_parity as _lp
                return _lp.restamp_below_floor_note(
                    note_text, category or name, name, label_legs)
            except Exception:
                return note_text
        if not legs:
            # NE27: an empty pool with a booked code is a standing code,
            # not a missing slip — render the row so the code is visible.
            # No legs are fabricated; combined odds / hit rate are None.
            # (An empty pool with NO code still creates nothing: a code
            # can never be minted for zero legs.)
            # D-21: resolve across the three codes-map keyings (see
            # _slip_code) — a renamed slip's code may sit under its
            # config display name or its internal name.
            standing = _slip_code(
                codes, {"name": name, "category": category}, display)
            if standing:
                slips.append({
                    "name": name,
                    "category": category,
                    "note": _floor_note(
                        (note + " Standing code — already booked; no "
                         "legs in this board's pool, so nothing is "
                         "re-booked.").strip(), []),
                    "legs": [],
                    "leg_summaries": [],
                    "combined_odds": None,
                    "hit_rate": None,
                    "standing_code": True,
                    "metrics_line": metrics_line,
                    "empty_reason": empty_reason,
                    "pool_counts": pool_counts,
                    "qualified": (info_extra or {}).get("qualified"),
                    "tier1_pool_proof":
                        (info_extra or {}).get("tier1_pool_proof"),
                    "shortfall": (info_extra or {}).get("shortfall"),
                    "fixture_coverage":
                        (info_extra or {}).get("fixture_coverage"),
                })
                return
            # No legs: the category still renders, with its real
            # empty reason and pool counts (11 Dec 2026) — never a
            # generic placeholder, never silently dropped. No code
            # can be minted for zero legs; the row says why.
            slips.append({
                "name": name, "category": category,
                "note": _floor_note(
                    (note + " " + (empty_reason or "")).strip(), []),
                "legs": [], "leg_summaries": [],
                "combined_odds": None, "hit_rate": None,
                "metrics_line": metrics_line,
                "empty_reason": empty_reason,
                "pool_counts": pool_counts,
                "qualified": (info_extra or {}).get("qualified"),
                "tier1_pool_proof":
                    (info_extra or {}).get("tier1_pool_proof"),
                "shortfall": (info_extra or {}).get("shortfall"),
                "fixture_coverage":
                    (info_extra or {}).get("fixture_coverage"),
            })
            return
        if len(legs) > MAX_LEGS_PER_SLIP:
            nparts = (len(legs) + MAX_LEGS_PER_SLIP - 1) // MAX_LEGS_PER_SLIP
            for pi in range(nparts):
                chunk = legs[pi * MAX_LEGS_PER_SLIP:(pi + 1) * MAX_LEGS_PER_SLIP]
                start = pi * MAX_LEGS_PER_SLIP + 1
                end = pi * MAX_LEGS_PER_SLIP + len(chunk)
                add(f"{name} — Part {pi + 1} (legs {start}–{end})", chunk,
                    note + f" Part {pi + 1} of {nparts}.",
                    category=(f"{category}_part{pi + 1}"
                              if category else None),
                    metrics_line=metrics_line)
            return
        combined = 1.0
        hit = 1.0
        for v in legs:
            combined *= float(v["odds"])
            hit *= float(v["confidence"]) / 100.0
        if not legs:
            combined = None
            hit = None
        if combined_override is not _NA:
            combined = combined_override
        if hit_override is not _NA:
            hit = hit_override
        projected_legs = [_leg_object(v) for v in legs]
        # Printed order is the rank order slip-build verifies
        # (F-354). The builder sorts full verdict objects, then
        # this projection restamps ranking fields and drops
        # others, so the shipped legs can sit inverted against
        # the key the checklist recomputes from the file plus
        # the verdict fill. Sort the projected legs by that
        # exact key here. Composition does not change, only
        # order. Replay3 gen1217 failed ev_plus_six and
        # lottery_ticket on this inversion.
        _cat_name = category or ""
        _cat = next((c for c in cfg.get("categories") or []
                     if c.get("name") == _cat_name), None)
        if _cat is not None and len(projected_legs) > 1:
            try:
                import run_checklist as _rc
                _pairs = list(zip(legs, projected_legs))
                _keys = [_rc.category_rank_key(
                    _cat, proj, byid.get(proj.get("eventId")))
                    for _leg, proj in _pairs]
                if all(k is not None for k in _keys):
                    _pairs = [pair for _k, pair in
                              sorted(zip(_keys, _pairs),
                                     key=lambda item: item[0])]
                    legs = [pair[0] for pair in _pairs]
                    projected_legs = [pair[1] for pair in _pairs]
            except Exception:
                pass
        slips.append({
            "name": name,
            "category": category,
            "note": _floor_note(note, projected_legs),
            # Full leg objects in the Overnight shape (defect 2 fix):
            # never bare eventId strings. leg_summaries stay as the
            # report's display strings.
            "legs": projected_legs,
            "leg_summaries": [
                f"{v['home']} v {v['away']} — {_display_market_name(v['market'], v.get('specifier'))} {v['outcome']} @ {fmt_odds(v['odds'])} ({v['confidence']}%)"
                + (" (ladder)" if mark_ladder
                   and (v.get("specifier") or "") in ("total=1.5", "total=2.5")
                   and str(v.get("outcome", "")).startswith("Over") else "")
                + _sharp_flag_suffix(v)
                for v in legs
            ],
            "combined_odds": combined,
            "hit_rate": hit,
            "empty_reason": empty_reason,
            "pool_counts": pool_counts,
            "joint_honesty": (info_extra or {}).get("joint_honesty"),
            "overlap": (info_extra or {}).get("overlap"),
            "honesty": (info_extra or {}).get("honesty"),
            "joint_rates": (info_extra or {}).get("joint_rates"),
            "metrics_line": metrics_line or (info_extra or {}).get(
                "metrics_line"),
            "qualified": (info_extra or {}).get("qualified"),
            "tier1_pool_proof":
                (info_extra or {}).get("tier1_pool_proof"),
            "shortfall": (info_extra or {}).get("shortfall"),
            "fixture_coverage":
                (info_extra or {}).get("fixture_coverage"),
            "singles": [
                {"legs": [_leg_object(single["legs"][0])],
                 "metrics": single.get("metrics"),
                 "metrics_line": single.get("metrics_line")}
                for single in (info_extra or {}).get("singles") or []
                if single.get("legs")],
        })

    def fam(name, info, note="", category=None):
        legs = list(info["legs"])
        qualified = info["qualified"]
        capped = legs  # slip_builder already capped at the config max_legs
        q = (f"{qualified} qualified; top {len(capped)} by confidence."
             if qualified > 40 else f"{qualified} qualified.")
        add(name, capped, (note + " " + q).strip(),
            mark_ladder=bool(info["category"].get("mark_ladder")),
            category=category,
            empty_reason=info.get("empty_reason"),
            pool_counts=info.get("pool_counts"), info_extra=info,
            metrics_line=info.get("metrics_line"))

    # Categories in config order. Singles categories are rendered as one
    # slip entry (10 legs) with no combined odds / hit rate — the booker
    # mints one code per leg.
    for cat in cfg["categories"]:
        name = cat["name"]
        # Phase 4 (10 Dec 2026): a category the builder did not build
        # (top_5 while the Phase 4 flag is OFF) has no entry in built —
        # skip it instead of KeyErroring. The report shows exactly the
        # slips that were built.
        if name not in built:
            continue
        info = built[name]
        legs = info["legs"]
        note = cat.get("note") or ""
        # D-21: the table shows the ACHIEVED display name (renamed
        # when the slip fell short); the internal name rides along
        # as "category" so slips.json records both.
        # D1/D4: approved name wins over any stale display name.
        disp = board_presentation.slip_display_name(
            name, info.get("display_name") or display[name])
        # Builder notes ride on every branch. The singles and
        # filter branches used to drop them, so a below-floor
        # label stamped by the builder never reached slips.json
        # and the validator failed the Singles Basket on
        # 24 Dec 2026 although the legs were labelled upstream.
        extra = "; ".join([s for s in (info.get("notes") or [])
                           + ([info["shortfall"]]
                              if info.get("shortfall") else []) if s])
        if cat["source"] == "filter":
            fam(disp, info, (note + " " + extra).strip(),
                category=name)
        elif cat.get("singles"):
            add(disp, legs, (note + " " + extra).strip(),
                combined_override=None, hit_override=None, category=name,
                empty_reason=info.get("empty_reason"),
                pool_counts=info.get("pool_counts"), info_extra=info,
                metrics_line=info.get("metrics_line"))
        else:
            # Shortfall/notes ride in the note so a short slip shows
            # its reason on the board, not just its legs.
            add(disp, legs, (note + " " + extra).strip(), category=name,
                empty_reason=info.get("empty_reason"),
                pool_counts=info.get("pool_counts"), info_extra=info,
                metrics_line=info.get("metrics_line"))
    return slips


# ------------------------------------------------------- raw-data distill

def _data(stats, key):
    v = stats.get(key)
    if isinstance(v, list) and v:
        return v[0].get("data") or {}
    return v or {}


def _table_row(event, uid):
    """League-table row for one team uid, or None."""
    try:
        tables = _data(event["stats"], "stats_season_tables").get("tables") or []
        for t in tables:
            for row in t.get("tablerows") or []:
                team = row.get("team") or {}
                if team.get("uid") == uid:
                    return row
    except Exception:
        pass
    return None


def _fmt_table_row(row):
    if not row:
        return None
    try:
        played = row.get("total")
        played = played if isinstance(played, int) else None
        parts = []
        if row.get("pos") is not None:
            parts.append(f"Pos {row['pos']}")
        if row.get("pointsTotal") is not None:
            parts.append(f"{row['pointsTotal']} points")
        w = row.get("winTotal")
        d = row.get("drawTotal")
        l = row.get("lossTotal")
        if w is not None and d is not None and l is not None:
            parts.append(f"W{w} D{d} L{l}")
            if played is None:
                played = w + d + l
        if played is not None:
            parts.append(f"P{played}")
        gf = row.get("goalsForTotal")
        ga = row.get("goalsAgainstTotal")
        if gf is not None and ga is not None:
            parts.append(f"GF {gf} GA {ga}")
        return " · ".join(parts) if parts else None
    except Exception:
        return None


def _fmt_goals_split(row, home_side):
    """Goals scored/conceded in home or away games, from the table row."""
    if not row:
        return None
    try:
        if home_side:
            gf = row.get("goalsForHome")
            ga = row.get("goalsAgainstHome")
            played = row.get("home")
        else:
            gf = row.get("goalsForAway")
            ga = row.get("goalsAgainstAway")
            played = row.get("away")
        if gf is None or ga is None:
            return None
        per = ""
        if isinstance(played, int) and played > 0:
            per = f" ({gf / played:.2f} scored, {ga / played:.2f} conceded per game)"
        return f"GF {gf} GA {ga} in {played} games{per}"
    except Exception:
        return None


def _fmt_form(event, side):
    try:
        teams = _data(event["stats"], "form").get("teams") or {}
        entry = teams.get(side) or {}
        form = entry.get("form") or []
        # The form list is newest-first (the streak matches the list head).
        last5 = "".join(f.get("type", "?") for f in form[:5])
        streak = entry.get("streak") or {}
        s = f"Last 5: {last5}" if last5 else None
        if streak.get("type") and streak.get("value"):
            s = (s + f" · streak {streak['type']}{streak['value']}") if s else None
        return s
    except Exception:
        return None


def _fmt_h2h(event, home_uid, away_uid):
    try:
        matches = _data(event["stats"], "h2h").get("matches") or []
        if not matches:
            return None
        hw = d = aw = 0
        goals = 0
        parsed = 0
        for m in matches:
            teams = m.get("teams") or {}
            res = m.get("result") or {}
            hg = res.get("home")
            ag = res.get("away")
            if not isinstance(hg, int) or not isinstance(ag, int):
                continue
            parsed += 1
            goals += hg + ag
            home_is_home = (teams.get("home") or {}).get("uid") == home_uid
            home_goals = hg if home_is_home else ag
            away_goals = ag if home_is_home else hg
            if home_goals > away_goals:
                hw += 1
            elif home_goals == away_goals:
                d += 1
            else:
                aw += 1
        if parsed == 0:
            return f"{len(matches)} past meetings listed, no scorelines parsed"
        avg = goals / parsed if parsed else 0
        return (f"{parsed} meetings: home wins {hw}, draws {d}, away wins {aw} · "
                f"{avg:.2f} goals/game")
    except Exception:
        return None


def _find_line_rates(entry, depth=0):
    """Recursively find a dict of line -> over/under rates in an OU entry."""
    if not isinstance(entry, dict) or depth > 3:
        return None
    line_keys = {"0.5", "1.5", "2.5", "3.5", "4.5", "5.5"}
    for k, v in entry.items():
        if isinstance(v, dict):
            keys = set(v.keys())
            if keys & line_keys:
                out = {}
                for lk in sorted(keys & line_keys, key=float):
                    lv = v[lk]
                    if isinstance(lv, dict):
                        over = lv.get("over")
                        under = lv.get("under")
                        if isinstance(over, (int, float)):
                            out[lk] = (over, under)
                    elif isinstance(lv, (int, float)):
                        out[lk] = (lv, None)
                if out:
                    return out
            found = _find_line_rates(v, depth + 1)
            if found:
                return found
    return None


def _fmt_ou_rates(event, uid):
    try:
        ou = _data(event["stats"], "stats_season_overunder")
        stats = ou.get("stats") or {}
        entry = None
        for k, e in stats.items():
            team = (e or {}).get("team") or {}
            if team.get("_id") == uid:
                entry = e
                break
        if not entry:
            return None, None
        rates = _find_line_rates(entry)
        if rates and "2.5" in rates:
            def pct(pair):
                over, under = pair
                if over is None:
                    return None
                # Payload stores counts (over+under == matches), not fractions.
                denom = (over or 0) + (under or 0)
                if denom and over > 1:
                    return over / denom * 100
                return over * 100
            o25 = pct(rates["2.5"])
            u25 = pct((rates["2.5"][1], rates["2.5"][0])) if rates["2.5"][1] is not None else None
            s = f"Over 2.5: {o25:.0f}%" if o25 is not None else None
            if s and u25 is not None:
                s += f" · Under 2.5: {u25:.0f}%"
            if "1.5" in rates:
                o15 = pct(rates["1.5"])
                if o15 is not None:
                    s += f" · Over 1.5: {o15:.0f}%"
            return s, f"{entry.get('matches')} games"
        gs = (entry.get("goalsscored") or {}).get("ft") or {}
        cd = (entry.get("conceded") or {}).get("ft") or {}
        if gs.get("average") is not None:
            return (f"Goals scored {gs['average']:.2f}/game · conceded "
                    f"{cd.get('average', 0):.2f}/game (Over/Under line rates not in payload)"), \
                   f"{entry.get('matches')} games"
        return None, None
    except Exception:
        return None, None


def _top_scorer_team(p):
    """Team name for a top-scorer entry, where the payload carries one.

    In the gismo payload ``p["teams"]`` is a dict keyed by team uid whose
    values carry no name (verified on the 5 Dec season_topgoals extract:
    ``{"17": {"goals": 11, "matches": 13, ...}}``) — so this returns None
    for the usual shape rather than inventing a name. It only returns a
    name when a teams/team entry actually carries one.
    """
    teams = p.get("teams")
    if isinstance(teams, dict):
        for t in teams.values():
            if isinstance(t, dict):
                nm = t.get("name") or t.get("mediumname") or t.get("shortname")
                if nm:
                    return nm
        return None
    if isinstance(teams, list):
        for t in teams:
            if isinstance(t, dict):
                nm = t.get("name") or t.get("mediumname")
                if nm:
                    return nm
    team = p.get("team")
    if isinstance(team, dict):
        return team.get("name") or team.get("mediumname")
    return None


def _fmt_top_scorers(event):
    # FIX3 Fix 4 (5 Dec 2026): the old code read p.get("goals"), a key that
    # never exists on a gismo topgoals entry — goals live at
    # p["total"]["goals"] (matches at p["total"]["matches"]). The row could
    # never render as written; 197 fixtures on the 5 Dec board carry a
    # non-empty players list (e.g. Haaland, 11 goals in 13).
    try:
        tg = _data(event["stats"], "stats_season_topgoals")
        players = tg.get("players") or []
        if not players:
            return None
        top = []
        for p in players[:3]:
            if not isinstance(p, dict):
                continue
            # FIX-FIRST (review F15): p["player"] may be explicitly None;
            # {}.get on None raised AttributeError and the outer try
            # dropped ALL three scorers for the fixture. Guard per player.
            _pl = p.get("player")
            name = p.get("name") or (_pl.get("name")
                                    if isinstance(_pl, dict) else None)
            total = p.get("total") or {}
            goals = total.get("goals") if isinstance(total, dict) else None
            if goals is None:
                goals = p.get("goals")
            if not name or goals is None:
                continue
            matches = total.get("matches") if isinstance(total, dict) else None
            team = _top_scorer_team(p)
            s = f"{name} — {goals} goals"
            if isinstance(matches, int):
                s += f" in {matches}"
            if team:
                s += f" ({team})"
            top.append(s)
        return "; ".join(top) if top else None
    except Exception:
        return None


def _injury_end_date(entry):
    """End date of an injury entry as a date, or None if absent/unparseable.

    Gismo stores it as {"date": "29/08/25"} (dd/mm/yy), the same format
    enrich_v2.py's gismo_injuries_for_team parses.
    """
    try:
        st = entry.get("status") or {}
        end = (st.get("end") or {}).get("date")
        if not end:
            return None
        return datetime.strptime(end, "%d/%m/%y").date()
    except (ValueError, TypeError):
        return None


def _fmt_injuries(event, home_uid=None, away_uid=None):
    # FIX3 Fix 4 (5 Dec 2026): the old code took
    # stats_season_injuries[0].data[:5] with NO team filter. The season
    # list is league-wide, so Chelsea's row listed Coventry / Man Utd /
    # Leeds players and Exeter's listed Gateshead / Newport players (163
    # fixtures on the 5 Dec board). Filter follows the same rule
    # enrich_v2.py's gismo_injuries_for_team uses: the entry's
    # uniqueteam._id must equal the fixture's home or away uid, and an
    # entry whose end date passed before kickoff is already returned.
    # If no team-filtered entry exists, return None (honest NPA) — never
    # another club's players. If the team uids are unknown, return None
    # too: an unfiltered list is worse than no list.
    try:
        inj = _data(event["stats"], "stats_season_injuries")
        if isinstance(inj, list):
            if not inj:
                return "None listed in the season data"
            if home_uid is None and away_uid is None:
                return None
            ko = None
            try:
                ko_raw = (event or {}).get("kickoff_wat") or ""
                ko = datetime.strptime(ko_raw[:10], "%Y-%m-%d").date()
            except (ValueError, TypeError):
                ko = None
            names = []
            for it in inj:
                if not isinstance(it, dict):
                    continue
                ut = it.get("uniqueteam") or it.get("team") or {}
                uid = ut.get("_id") if isinstance(ut, dict) else None
                if uid != home_uid and uid != away_uid:
                    continue
                end_d = _injury_end_date(it)
                if ko is not None and end_d is not None and end_d < ko:
                    continue
                nm = it.get("name") or (it.get("player") or {}).get("name")
                if not nm:
                    continue
                team_nm = (ut.get("mediumname") or ut.get("name")
                           if isinstance(ut, dict) else None)
                names.append(f"{nm} ({team_nm})" if team_nm else nm)
                if len(names) >= 5:
                    break
            if not names:
                return None
            return "; ".join(names)
        return None
    except Exception:
        return None


def _cell(cell):
    """(value, source, retrieved_at) from an enrichment val() cell.

    Tolerates a bare value, a missing cell and a non-dict cell — a missing
    key must render NPA, never crash the build.
    """
    if isinstance(cell, dict):
        return cell.get("value"), cell.get("source") or "—", cell.get("retrieved_at") or "—"
    if cell is None:
        return None, "—", "—"
    return cell, "—", "—"


def _fnum(v):
    """float(v) or None — a non-numeric enrichment value renders NPA,
    never crashes the row builder."""
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _fmt_wdl(form_last5):
    """'WLLLW (+2, -1, -3, -1, +1)' from a livescore form_last5 list of
    {result, margin} dicts. Draws carry no margin and show as '—'."""
    try:
        if not form_last5:
            return None
        letters = "".join((x or {}).get("result", "?") for x in form_last5
                          if isinstance(x, dict))
        margins = []
        for x in form_last5:
            if not isinstance(x, dict):
                continue
            m = x.get("margin")
            margins.append(f"{m:+d}" if isinstance(m, int) else "—")
        s = letters
        if margins:
            s += " (" + ", ".join(margins) + ")"
        return s
    except Exception:
        return None


def _livescore_block(enrich):
    """The livescore block of one fixture's enrichment record, or None.

    Agent B (fix2-enrich) writes it at rec["livescore"]; tolerate the
    other plausible homes so a field-name move by B does not break the
    render — absence renders NPA, never a crash. Shape (B, 5 Dec 2026):
    {"source", "retrieved_at", "status", "match_id",
     "referee": {"name", "id"} | None, "matchday": int | None,
     "stadium": {"name", "city", "capacity"},
     "teams": {"home"/"away": {"league_position": {"position", "of"} | None,
                               "form_rating": int | None,
                               "form_last5": [{"result", "margin"}]}},
     "missing_fields": [...],
     "agreement": {"referee_agrees_with_gismo",
                   "league_position_agrees_with_tables": {"home","away"},
                   "form_wdl_agrees_with_form_last5": {"home","away"}}}
    """
    if not isinstance(enrich, dict):
        return None
    for loc in (enrich.get("livescore"),
                (enrich.get("enrichment") or {}).get("livescore"),
                (enrich.get("distill_additions") or {}).get("livescore")):
        if isinstance(loc, dict):
            return loc
    return None


def _gismo_referee(enrich, event):
    """Gismo referee identity as {"name", "id"} or None.

    Prefers the enrichment val cell (Agent B's corrected read of
    match_info.data.referee); falls back to the event's own match_info
    doc, which carries the same referee object.
    """
    try:
        enr_inner = (enrich or {}).get("enrichment") or {}
        ref = (enr_inner.get("referee") or {}).get("referee") or {}
        v = ref.get("value") if isinstance(ref, dict) else None
        if isinstance(v, dict) and v.get("name"):
            return {"name": v.get("name"), "id": v.get("_id") or v.get("id")}
        if isinstance(v, str) and v:
            return {"name": v, "id": None}
        mi = _data((event or {}).get("stats") or {}, "match_info")
        r = mi.get("referee") or {}
        if isinstance(r, dict) and r.get("name"):
            return {"name": r.get("name"), "id": r.get("_id") or r.get("id")}
        return None
    except Exception:
        return None


def _referee_agrees(gismo, livescore):
    """True/False/None: do the gismo and livescore referees agree?

    Name equality, or id equality when both ids are known. None when
    one side is missing — not comparable, not a disagreement.
    """
    try:
        if not gismo or not livescore:
            return None
        gn, ln = gismo.get("name"), livescore.get("name")
        if gn and ln and gn == ln:
            return True
        gi, li = gismo.get("id"), livescore.get("id")
        if gi is not None and li is not None:
            return gi == li
        if gn and ln:
            return False
        return None
    except Exception:
        return None


def _agreement_txt(flag):
    if flag is True:
        return "agreement: YES"
    if flag is False:
        return "agreement: NO — DISAGREES"
    return "agreement: not comparable (one side missing)"


def _enrichment_rows(enrich, event):
    """FIX3 Fix 5 rows: fields distilled into enrichment_v2.json that had
    no row in either HTML file. Returns (metric, value, source, ts,
    present) tuples. Every row carries its source + retrieval timestamp;
    a genuinely absent field renders NPA, never blank. Only these listed
    rows are added — the raw dropdown is NOT rewired to read
    enrichment_v2.json wholesale (that is a bigger refactor; see DIFF-C).
    """
    rows = []
    enr = enrich if isinstance(enrich, dict) else {}
    enr_inner = enr.get("enrichment") or {}
    ts_enr = enr.get("retrieved_at") or "—"
    mp = enr_inner.get("match_performance") or {}
    tac = enr_inner.get("tactical") or {}
    da = enr.get("distill_additions") or {}

    # Formation + manager (per side, from the tactical val cells).
    for side, key in (("Home", "home"), ("Away", "away")):
        tside = tac.get(key) or {}
        form_v, form_src, form_ts = _cell(tside.get("formation"))
        xi_v, _, _ = _cell(tside.get("xi_avg_age"))
        val = None
        if form_v:
            val = str(form_v)
            if xi_v is not None:
                val += f" · avg XI age {xi_v}"
        rows.append((f"Formation — {side}", val, form_src, form_ts, val is not None))
        mgr_v, mgr_src, mgr_ts = _cell(tside.get("manager"))
        rows.append((f"Manager — {side}",
                     str(mgr_v) if mgr_v else None, mgr_src, mgr_ts, mgr_v is not None))

    # Avg-squad players (audit fix 6): identity+position surfaced from
    # distill_additions; player markets are an explicit non-goal (no
    # player-level model, market_register.NON_GOALS) -- stated on the
    # row so coverage never implies they were priced.
    _asp = da.get("avg_squad_players") or {}
    for side, key in (("Home", "home"), ("Away", "away")):
        plist = _asp.get(key) or []
        val = None
        if isinstance(plist, list) and plist:
            names = [str(p.get("name")) for p in plist
                     if isinstance(p, dict) and p.get("name")]
            if names:
                val = (f"{len(names)} listed: " + ", ".join(names[:11])
                       + (" …" if len(names) > 11 else "")
                       + " · player markets not priced (explicit "
                         "non-goal, no player model)")
        rows.append((f"Avg-squad players — {side}", val,
                     "Season squad statistics",
                     ts_enr, val is not None))

    # Fun facts (gismo match_funfacts, distilled; capped at 3 sentences).
    facts = da.get("funfacts") or []
    if isinstance(facts, list) and facts:
        shown = [str(f) for f in facts[:3] if f]
        val = " · ".join(shown)
        if len(facts) > 3:
            val += f" (+{len(facts) - 3} more)"
    else:
        val = None
    rows.append(("Fun facts", val, "Season match facts",
                 ts_enr, val is not None))

    # Audit fixes 4-5 rows: book-probability cross-check, odds
    # staleness, early payout, season card leaders, referee roster.
    bm = enr_inner.get("betting_market") or {}
    xc_v, xc_src, xc_ts = _cell(bm.get("book_probability_crosscheck"))
    xc_val = None
    if isinstance(xc_v, dict):
        xc_val = ("%d markets checked · median book margin %.3f · "
                  "%d flagged (max deviation %.3f on %s)"
                  % (xc_v.get("markets_checked", 0),
                     xc_v.get("median_book_margin") or 0,
                     xc_v.get("flagged_markets", 0),
                     xc_v.get("max_deviation") or 0,
                     xc_v.get("worst_market") or "?"))
    rows.append(("Book probability cross-check", xc_val, xc_src, xc_ts,
                 xc_val is not None))
    st_v, st_src, st_ts = _cell(bm.get("odds_staleness"))
    st_val = None
    if isinstance(st_v, dict):
        st_val = ("%s · last odds change %.2fh before fetch%s"
                  % (st_v.get("bucket") or "?",
                     st_v.get("age_hours_at_retrieval") or 0,
                     " · recently moved" if st_v.get("recently_moved")
                     else ""))
    rows.append(("Odds staleness", st_val, st_src, st_ts,
                 st_val is not None))
    ep_v, ep_src, ep_ts = _cell(bm.get("early_payout"))
    ep_val = None
    if isinstance(ep_v, dict) and ep_v.get("supported"):
        ep_val = "; ".join("%s %s" % (e.get("market"), e.get("name"))
                           for e in ep_v["supported"][:6])
    rows.append(("Early payout supported", ep_val, ep_src, ep_ts,
                 ep_val is not None))
    tc = da.get("season_topcards") or []
    tc_val = None
    if isinstance(tc, list) and tc:
        tc_val = "; ".join(
            "%s %sY/%sR in %s" % (p.get("name"), p.get("yellow_cards"),
                                  p.get("red_cards"), p.get("matches"))
            for p in tc[:3] if isinstance(p, dict))
    rows.append(("Season card leaders", tc_val,
                 "Season card statistics", ts_enr,
                 tc_val is not None))
    sr = da.get("season_referees") or {}
    sr_val = None
    if isinstance(sr, dict) and sr.get("roster_size"):
        sr_val = "roster %d" % sr["roster_size"]
        if sr.get("match_referee_in_roster") is not None:
            sr_val += (" · match referee on roster: %s"
                       % ("yes" if sr["match_referee_in_roster"] else "no"))
    rows.append(("Season referee roster", sr_val,
                 "Season referee record",
                 ts_enr, sr_val is not None))

    # Next-5 fixtures (congestion context, per side).
    nx = da.get("next5") or {}
    for side, key in (("Home", "home"), ("Away", "away")):
        lst = nx.get(key) or []
        val = None
        if isinstance(lst, list) and lst:
            parts = []
            for m in lst[:5]:
                if not isinstance(m, dict):
                    continue
                d = m.get("date") or "?"
                parts.append(f"{d}: {m.get('home') or '?'} v {m.get('away') or '?'}")
            val = "; ".join(parts) if parts else None
        rows.append((f"Next 5 fixtures — {side}", val,
                     "Season next matches", ts_enr, val is not None))

    # 1st-half corner markets (odds, from the event's own market list).
    fh = da.get("first_half_corner_markets") or []
    val = None
    if isinstance(fh, list) and fh:
        parts = []
        for m in fh:
            if not isinstance(m, dict):
                continue
            outs = m.get("outcomes") or {}
            if isinstance(outs, dict) and outs:
                oc = " · ".join(f"{k} @ {v}" for k, v in outs.items())
            else:
                oc = "no outcomes listed"
            parts.append(f"{m.get('name') or '?'}: {oc}")
        val = "; ".join(parts) if parts else None
    ts_odds = ((event or {}).get("odds") or {}).get("retrieved_at") or "—"
    rows.append(("1st-half corner markets", val,
                 "Bookmaker event record", ts_odds, val is not None))

    # Combined expected corners + total-corners hit rates (last-5 rates).
    ngr = enr.get("non_goal_rates") or {}
    ngr_src = ngr.get("source") or "season match statistics, last 5 matches"
    ngr_ts = ngr.get("retrieved_at") or ts_enr
    for side, key in (("Home", "home"), ("Away", "away")):
        sd = ngr.get(key) or {}
        val = None
        if isinstance(sd, dict):
            ce = sd.get("combined_expected_corners")
            if ce is not None:
                bits = [f"Combined expected {ce}"]
                avg = sd.get("total_corners_avg")
                n = sd.get("total_corners_n")
                if avg is not None:
                    bits.append(f"avg total {avg}" + (f" over {n} matches" if n else ""))
                hr = sd.get("total_corners_hit_rates") or {}
                if isinstance(hr, dict) and hr:
                    for line in (8.5, 9.5, 10.5, 11.5):
                        v = hr.get(f"over_{line}")
                        if v is not None:
                            bits.append(f"Over {line}: {v:.0f}%")
                val = " · ".join(bits)
        rows.append((f"Combined expected corners — {side}", val,
                     ngr_src, ngr_ts, val is not None))

    # 15-min goal bands (timeline last-10, per side).
    gt = enr.get("goal_timing") or {}
    gt_src = gt.get("source") or "Season match timeline, last 10 matches"
    gt_ts = gt.get("retrieved_at") or ts_enr
    bands = ["0-15", "16-30", "31-45+", "46-60", "61-75", "76-90+"]
    for side, key in (("Home", "home"), ("Away", "away")):
        td = gt.get(key) or {}
        val = None
        if isinstance(td, dict) and (td.get("matches_with_data") or 0) > 0:
            scored = td.get("goals_scored_by_band") or {}
            conceded = td.get("goals_conceded_by_band") or {}
            s = " · ".join(f"{b}' {scored.get(b, 0)}" for b in bands)
            c = " · ".join(f"{b}' {conceded.get(b, 0)}" for b in bands)
            val = (f"Scored: {s} · Conceded: {c} "
                   f"(n={td.get('matches_with_data')} timelines)")
        rows.append((f"Goal timing, 15-min bands — {side}", val,
                     gt_src, gt_ts, val is not None))

    # Over 3.5% / failed-to-score% / strength of schedule (per side).
    sos = mp.get("strength_of_schedule_last5_opponent_ppg") or {}
    for side, key in (("Home", "home"), ("Away", "away")):
        perf = mp.get(key) or {}
        o35_v, o35_src, o35_ts = _cell(perf.get("over35_pct"))
        o35 = _fnum(o35_v)
        rows.append((f"Over 3.5% — {side}",
                     f"{o35:.1f}%" if o35 is not None else None,
                     o35_src, o35_ts, o35 is not None))
        fts_v, fts_src, fts_ts = _cell(perf.get("failed_to_score_pct_last10"))
        fts = _fnum(fts_v)
        rows.append((f"Failed to score % (last 10) — {side}",
                     f"{fts:.1f}% of last 10" if fts is not None else None,
                     fts_src, fts_ts, fts is not None))
        sos_v, sos_src, sos_ts = _cell(sos.get(key))
        sosn = _fnum(sos_v)
        rows.append((f"Strength of schedule (opp PPG, last 5) — {side}",
                     f"opponent PPG {sosn:.2f}" if sosn is not None else None,
                     sos_src, sos_ts, sosn is not None))
    return rows


def _livescore_rows(enrich, event):
    """Livescore rows (FIX3 Fix 5, routing decision 5 Dec ~15:06 WAT).

    Reads Agent B's rec["livescore"] block DEFENSIVELY: every field via
    .get with fallbacks, absence renders NPA, a missing block never
    crashes the build. Where gismo and livescore both hold the same field
    (referee, stadium, league position, form/WDL) BOTH values are shown
    with the agreement flag — never silently one picked over the other.
    """
    rows = []
    enr = enrich if isinstance(enrich, dict) else {}
    enr_inner = enr.get("enrichment") or {}
    ls = _livescore_block(enr)
    ls_src = (ls or {}).get("source") or "livescore.sportybet.com"
    ls_ts = (ls or {}).get("retrieved_at") or enr.get("retrieved_at") or "—"

    # Referee: gismo vs livescore, both shown + agreement flag.
    gref = _gismo_referee(enrich, event)
    lref = (ls or {}).get("referee") or {}
    lref_name = lref.get("name") if isinstance(lref, dict) else None
    lref_id = lref.get("id") if isinstance(lref, dict) else None
    g_txt = f"{gref['name']}" + (f" (id {gref['id']})" if gref.get("id") else "") if gref else "—"
    l_txt = f"{lref_name}" + (f" (id {lref_id})" if lref_id else "") if lref_name else "—"
    flag = _referee_agrees(gref, {"name": lref_name, "id": lref_id} if lref_name else None)
    val = (f"Season record: {g_txt} · Live score record: {l_txt} · {_agreement_txt(flag)}"
           if (gref or lref_name) else None)
    rows.append(("Referee (season record and live score record)", val, ls_src, ls_ts, val is not None))

    # Stadium + capacity (livescore) vs the gismo venue row.
    st = (ls or {}).get("stadium") or {}
    st_name = st.get("name") if isinstance(st, dict) else None
    val = None
    if st_name:
        val = st_name
        if st.get("city"):
            val += f", {st['city']}"
        if st.get("capacity") is not None:
            val += f" (capacity {st['capacity']})"
        gstad = ((event or {}).get("stats") or {}).get("stadium") or {}
        gname = gstad.get("name")
        if gname:
            if gname == st_name:
                val += " · agrees with season venue record"
            else:
                val += f" · Differs from season venue record: {gname}"
                if gstad.get("capacity") is not None:
                    val += f" (capacity {gstad['capacity']})"
    rows.append(("Stadium (livescore)", val, ls_src, ls_ts, val is not None))

    # Matchday.
    md = (ls or {}).get("matchday")
    rows.append(("Matchday (livescore)",
                 f"Matchday {md}" if isinstance(md, int) else None,
                 ls_src, ls_ts, isinstance(md, int)))

    # League position + form rating / last-5 WDL, per side, with the
    # gismo/table/form counterparts and the agreement flag.
    mp = enr_inner.get("match_performance") or {}
    ids = ((event or {}).get("stats") or {}).get("ids") or {}
    for side, key in (("Home", "home"), ("Away", "away")):
        teams = (ls or {}).get("teams") or {}
        tside = teams.get(key) or {}
        lp = tside.get("league_position") or {}
        pos = lp.get("position") if isinstance(lp, dict) else None
        of = lp.get("of") if isinstance(lp, dict) else None
        val = None
        if pos is not None:
            val = f"Pos {pos}" + (f" of {of}" if of else "")
            tpos_v, _, _ = _cell((mp.get(key) or {}).get("league_position"))
            if tpos_v is None:
                row = _table_row(event, ids.get("home_uid" if key == "home" else "away_uid"))
                tpos_v = row.get("pos") if row else None
            if tpos_v is not None:
                flag = (pos == tpos_v)
                val += (f" · table says Pos {tpos_v} — "
                        f"{'agrees' if flag else 'DISAGREES'}")
            else:
                val += " · table position not available to compare"
        rows.append((f"League position (livescore) — {side}", val,
                     ls_src, ls_ts, val is not None))

        fr = tside.get("form_rating")
        wdl = _fmt_wdl(tside.get("form_last5"))
        val = None
        if fr is not None or wdl:
            bits = []
            if fr is not None:
                bits.append(f"Overall form {fr}/100")
            if wdl:
                bits.append(f"last 5: {wdl}")
            val = " · ".join(bits)
            # FIX-FIRST (review F11): compare the livescore WDL against
            # the ALL-COMPETITIONS last-5, not the league-only form_last5
            # — the livescore page shows recent form across competitions,
            # so the league comparison flagged a systematic false
            # DISAGREES. No _fmt_form fallback: it returns league form,
            # the wrong scope to compare.
            f5_v, _, _ = _cell((mp.get(key) or {}).get("form_last5_all_comps"))
            if f5_v:
                lw = "".join((x or {}).get("result", "?")
                             for x in (tside.get("form_last5") or [])
                             if isinstance(x, dict))
                flag = (lw == f5_v) if lw else None
                val += (f" · our form_last5 (all comps) {f5_v} — "
                        f"{'agrees' if flag else ('DISAGREES' if flag is False else 'not comparable')}")
        rows.append((f"Form rating + last-5 WDL (livescore) — {side}", val,
                     ls_src, ls_ts, val is not None))
    return rows


def raw_rows(event, verdict, msport, enrich=None):
    """Distilled raw-data rows: (metric, value, source, retrieved_at, status)."""
    st = event.get("stats") or {}
    ext = event.get("external") or {}
    odds = event.get("odds") or {}
    ts_stats = st.get("retrieved_at") or "—"
    ts_odds = odds.get("retrieved_at") or "—"
    ids = st.get("ids") or {}
    home_uid = ids.get("home_uid")
    away_uid = ids.get("away_uid")
    rows = []

    def add(metric, value, source, ts, present=True):
        rows.append((metric, value if present and value else "Not publicly available",
                     source, ts, "Verified" if present and value else "Not publicly available"))

    # Venue
    stadium = st.get("stadium") or {}
    venue = None
    if stadium.get("name"):
        venue = stadium["name"]
        if stadium.get("city"):
            venue += f", {stadium['city']}"
        if stadium.get("country"):
            venue += f", {stadium['country']}"
        if stadium.get("capacity"):
            venue += f" (capacity {stadium['capacity']})"
    add("Venue", venue, "Season data", ts_stats, bool(venue))

    # League table
    for side, uid in (("Home", home_uid), ("Away", away_uid)):
        row = _table_row(event, uid)
        add(f"League table — {side} ({(event.get('home') or verdict.get('home') or '—') if side == 'Home' else (event.get('away') or verdict.get('away') or '—')})",
            _fmt_table_row(row), "Season tables", ts_stats, row is not None)
        add(f"Goals home/away split — {side}",
            _fmt_goals_split(row, side == "Home"), "Season tables", ts_stats,
            _fmt_goals_split(row, side == "Home") is not None)

    # Form
    for side, key in (("Home", "home"), ("Away", "away")):
        f = _fmt_form(event, key)
        add(f"Last-5 form — {side}", f, "Season match form", ts_stats, f is not None)

    # H2H
    h = _fmt_h2h(event, home_uid, away_uid)
    add("Head-to-head", h, "Season head to head record", ts_stats, h is not None)

    # Over/Under rates
    for side, uid in (("Home", home_uid), ("Away", away_uid)):
        s, n = _fmt_ou_rates(event, uid)
        add(f"Over/Under rates — {side}", (s + f" ({n})") if s and n else s,
            "Season goals record", ts_stats, s is not None)

    # Both Halves measured rate (D-18, 10 Dec 2026): the rate behind a
    # Both Halves pick, counted from half-time scores; "Not publicly
    # available" when the fixture offers the market but no rate exists.
    _bh_offered = any(
        isinstance(m, dict) and "both halves under" in str(
            m.get("name") or m.get("desc") or "").lower()
        for m in ((event.get("odds") or {}).get("markets") or []))
    if _bh_offered:
        _r = verdict.get("both_halves_rate")
        if _r is not None:
            add("Both Halves Under 1.5 — No rate (measured)",
                f"{_r*100:.1f}% (home {verdict.get('both_halves_n_home')} matches, "
                f"away {verdict.get('both_halves_n_away')} matches)",
                verdict.get("both_halves_source") or "half-time scores",
                ts_stats, True)
        else:
            add("Both Halves Under 1.5 — No rate (measured)",
                None, "half-time scores", ts_stats, False)

    # Top scorers / injuries
    add("Top scorers (league)", _fmt_top_scorers(event), "Season top scorers", ts_stats,
        _fmt_top_scorers(event) is not None)
    inj = _fmt_injuries(event, home_uid, away_uid)
    add("Injuries / suspensions", inj, "Season injuries", ts_stats, inj is not None)

    # xG
    fm = ext.get("fotmob") or {}
    ts_fm = fm.get("retrieved_at") or "—"
    for side, key in (("Home", "xg_home"), ("Away", "xg_away")):
        xg = fm.get(key) or {}
        val = None
        if xg.get("xg") is not None:
            val = (f"xG {xg['xg']:.2f} · xG conceded {xg.get('xg_conceded', 0):.2f} · "
                   f"expected points {xg.get('x_points', 0):.2f}")
        add(f"Expected goals (xG) — {side}", val, "FotMob", ts_fm, val is not None)

    # Elo
    elo = ext.get("elo") or {}
    ts_elo = elo.get("retrieved_at") or "—"
    for side, key in (("Home", "home"), ("Away", "away")):
        e = elo.get(key) or {}
        val = None
        if e.get("elo") is not None:
            val = f"Elo {e['elo']}" + (f" · rank {e['rank']}" if e.get("rank") else "")
        add(f"Elo rating — {side}", val, "beyondELO", ts_elo, val is not None)

    # Weather
    w = ext.get("weather") or {}
    ts_w = w.get("retrieved_at") or "—"
    wv = w.get("value") or {}
    wval = None
    if wv.get("temperature_c") is not None:
        wval = (f"{wv.get('temperature_c')}°C · precipitation {wv.get('precipitation_mm')} mm · "
                f"wind {wv.get('wind_speed_kmh', wv.get('wind_speed', '?'))} km/h · "
                f"elevation {wv.get('elevation_m')} m")
        if wv.get("venue"):
            wval = f"{wv['venue']} — " + wval
    add("Weather at kickoff", wval,
        w.get("source") or "source not recorded", ts_w,
        wval is not None)

    # FootyMetrics
    fml = ext.get("footymetrics_league")
    fval = None
    if isinstance(fml, dict) and fml.get("url"):
        fval = f"League page: {fml['url']}"
    add("FootyMetrics league rates", fval, "FootyMetrics", ts_stats, fval is not None)

    # Market inventory + MSport
    add("Market inventory", f"{odds.get('market_count', '?')} markets offered by the bookmaker",
        "Bookmaker event record", ts_odds, True)
    if msport:
        m12 = msport.get("msport_1x2") or {}
        msel = msport.get("selected_market_price")
        parts = []
        if m12:
            parts.append("1X2 " + " / ".join(f"{k} {v}" for k, v in m12.items()))
        if msel:
            parts.append(f"selected market {msel}")
        val = "; ".join(parts) if parts else "No MSport price retrieved"
        status = "Verified"
        if msel and verdict.get("odds"):
            try:
                if abs(float(msel) - float(verdict["odds"])) >= 0.10:
                    status = "Conflicting"
            except (TypeError, ValueError):
                pass
        rows.append(("MSport comparison (Nigeria)", val, "MSport facts-center API",
                     "retrieved with this report", status))

    # FIX3 Fix 5 + livescore rows (5 Dec 2026). These read ONE fixture's
    # enrichment record, passed in by main() — the dropdown is NOT rewired
    # to read enrichment_v2.json wholesale. When enrich is None (file
    # missing/corrupt) the rows render NPA with that source named, so the
    # reader can tell "not loaded" from "genuinely absent". The builders
    # are fail-open: a bad value in one fixture's packet must never crash
    # the whole 06:00 build.
    try:
        extra = (list(_enrichment_rows(enrich, event))
                 + list(_livescore_rows(enrich, event)))
    except Exception:
        extra = []
    for metric, value, source, ts, present in extra:
        add(metric, value,
            source if enrich is not None else "Enrichment record not loaded for this build",
            ts, present and enrich is not None)
    return rows


# ------------------------------------------------------------ inventory
def inventory_rows(event, verdict):
    """(market_name, specifier, outcomes_str, is_selected) per inventory entry."""
    markets = (event.get("odds") or {}).get("markets") or []
    out = []
    want_name = str(verdict.get("market", "")).lower()
    want_out = str(verdict.get("outcome", ""))
    for m in markets:
        if not isinstance(m, dict):
            continue
        name = str(m.get("name") or m.get("desc") or "")
        spec = str(m.get("specifier") or m.get("specifiers") or "")
        outcomes = m.get("outcomes") or {}
        if isinstance(outcomes, dict):
            oc = " · ".join(f"{k} @ {fmt_odds(v)}" for k, v in outcomes.items())
        elif isinstance(outcomes, list):
            oc = " · ".join(
                f"{o.get('desc', o.get('description', '?'))} @ {fmt_odds(o.get('odds'))}"
                for o in outcomes if isinstance(o, dict))
        else:
            oc = ""
        selected = (name.lower() == want_name and want_out in str(outcomes))
        # Reader label: resolve the X.5 template line from the
        # specifier so no inventory surface prints the raw
        # placeholder. Selection matching above stays on the raw
        # booking identity name.
        out.append((_display_market_name(name, spec), spec, oc, selected))
    return out


# ---------------------------------------------------------------- HTML
CSS = """
:root{--black:#05070a;--ink:#101722;--text:#101722;--muted:#5b6b7d;--sky:#2e96ff;--sky-dark:#0874d8;--sky-soft:#e8f4ff;--white:#fff;--card:#fff;--bg:#f4f8fc;--line:#dbe7f3;--border:#dbe7f3;--good:#087a45;--good-bg:#e7f7ee;--caution:#9a6200;--caution-bg:#fff4d6;--bad:#b42318;--bad-bg:#fdeceb;--accent:#0874d8;--accent-bg:#e8f4ff}
*{box-sizing:border-box}html{scroll-behavior:auto;overflow-x:clip}body{margin:0;overflow-x:clip;max-width:100vw;background:var(--bg);color:var(--ink);font:16px/1.55 Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif}
a{color:var(--sky-dark)}button{font:inherit}main,.wrap{max-width:min(1180px,100vw);margin:0 auto;padding:0 20px 56px}
.hero{background:radial-gradient(circle at 88% 12%,rgba(46,150,255,.55),transparent 34%),linear-gradient(135deg,#05070a,#07182b 62%,#0a2c4d);color:var(--white);overflow:hidden;position:relative}
.hero:before{content:"";position:absolute;inset:auto -10% -55% 45%;height:320px;background:repeating-linear-gradient(115deg,rgba(255,255,255,.13) 0 2px,transparent 2px 18px);transform:rotate(-4deg);animation:drift 14s linear infinite}
@keyframes drift{to{transform:rotate(-4deg) translateX(54px)}}
.hero-inner{max-width:1180px;margin:0 auto;padding:28px 20px 38px;position:relative}.topbar{display:flex;align-items:center;justify-content:space-between;gap:16px}.brand{display:flex;align-items:center;gap:12px;font-weight:900}.mark{width:44px;height:44px;border-radius:14px;background:var(--white);color:var(--black);display:grid;place-items:center;font-size:28px;font-weight:950;position:relative;box-shadow:0 14px 34px rgba(46,150,255,.35)}.mark:after{content:"";width:10px;height:10px;border-radius:50%;background:var(--sky);position:absolute;right:7px;bottom:7px;animation:pulse 1.8s ease-in-out infinite}@keyframes pulse{50%{transform:scale(1.45);opacity:.65}}
.pause{border:1px solid rgba(255,255,255,.45);background:rgba(255,255,255,.1);color:var(--white);border-radius:999px;padding:10px 16px;min-height:44px;cursor:pointer;font-weight:800}.hero h1{font-size:clamp(38px,7vw,76px);line-height:.98;margin:34px 0 14px;max-width:860px;letter-spacing:-.04em}.hero p{max-width:780px;color:#d8ecff;font-size:clamp(17px,2.4vw,21px)}.hero-meta{display:flex;flex-wrap:wrap;gap:10px;margin-top:24px}.pill{border:1px solid rgba(255,255,255,.28);background:rgba(255,255,255,.09);border-radius:999px;padding:8px 13px;font-weight:750}
nav{position:sticky;top:0;z-index:20;background:rgba(255,255,255,.94);backdrop-filter:blur(14px);border-bottom:1px solid var(--line)}nav .nav-inner{max-width:1180px;margin:0 auto;padding:10px 20px;display:flex;gap:8px;overflow-x:auto}nav a{white-space:nowrap;text-decoration:none;font-weight:850;color:var(--ink);padding:9px 13px;border-radius:999px}nav a:hover{background:var(--sky-soft)}
section{margin-top:38px;scroll-margin-top:76px}h2[id],h3[id]{scroll-margin-top:76px}h2{font-size:clamp(28px,4vw,42px);line-height:1.08;letter-spacing:-.03em;margin:0 0 8px}h3{font-size:20px;margin:22px 0 8px}.lede,.sub{color:var(--muted);max-width:800px}.card,.tile,.panel,.slip,.fixture{background:var(--white);border:1px solid var(--line);border-radius:22px;box-shadow:0 12px 34px rgba(7,24,43,.07);padding:20px;margin:12px 0}
.badge{display:inline-flex;align-items:center;white-space:nowrap;flex:0 0 auto;border-radius:999px;padding:4px 10px;font-size:12px;font-weight:900;letter-spacing:.02em;text-transform:uppercase}.badge.pick,.badge.pass{background:var(--good-bg);color:var(--good)}.badge.nobet,.badge.bad{background:var(--bad-bg);color:var(--bad)}.badge.flag,.badge.sky{background:var(--sky-soft);color:var(--sky-dark)}.badge.warn{background:var(--caution-bg);color:var(--caution)}
.statgrid,.tiles{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;margin:12px 0}.stat,.tile{padding:20px;position:relative;overflow:hidden}.stat b,.tile b{display:block;font-size:36px;line-height:1;letter-spacing:-.04em}.tile span{color:var(--muted);font-weight:750}.tile small{display:block;color:var(--muted);margin-top:8px}
table{width:100%;max-width:100%;border-collapse:collapse;font-size:14px;display:block;overflow-x:auto}th,td{padding:7px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top;white-space:nowrap}td:first-child,th:first-child{white-space:normal;min-width:170px}pre{white-space:pre-wrap;overflow-wrap:anywhere;max-width:100%}code{overflow-wrap:anywhere}p,li,a,span,div{overflow-wrap:anywhere}ul{overflow-wrap:anywhere;word-break:break-word}nav{overflow:hidden}nav .nav-inner{max-width:100%}.card,.tile,.panel,.slip,.fixture,.stat,.metric,.fact{min-width:0}img,svg{max-width:100%}th{background:var(--sky-soft)}tr.sel td{background:var(--good-bg);font-weight:600}.num{font-variant-numeric:tabular-nums}.pos{color:var(--good);font-weight:700}.neg{color:var(--bad);font-weight:700}
details{border-top:1px solid var(--line);margin-top:12px;padding-top:10px}details summary{cursor:pointer;font-weight:900;color:var(--sky-dark);min-height:32px}details table{margin-top:6px}
.slips{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}.slip{display:flex;flex-direction:column;gap:14px;margin:0}.slip h3,.fixture h3{margin:0;line-height:1.2}.slip-top{display:flex;justify-content:space-between;gap:12px;align-items:start}.metrics{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}.metric{background:#f4f8fc;border-radius:14px;padding:10px}.metric b{display:block;font-size:19px}.metric span{color:var(--muted);font-size:12px;font-weight:800;text-transform:uppercase}
.code{display:flex;flex-direction:column;align-items:stretch;justify-content:flex-start;gap:12px;background:var(--black);color:var(--white);border-radius:16px;padding:13px 15px;overflow-wrap:anywhere}.code a{color:var(--white);font-weight:900}.code>div:last-child{display:flex;flex-wrap:wrap;gap:8px}.copy{white-space:nowrap;flex:0 0 auto;border:1px solid rgba(255,255,255,.45);background:rgba(255,255,255,.12);color:var(--white);border-radius:999px;padding:8px 12px;min-height:40px;cursor:pointer;font-weight:850}.empty{background:#fff8e6;border:1px solid #f2d492;color:#6b4a00;border-radius:16px;padding:13px 15px;font-weight:750}
.fixtures{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}.fixture{margin:0}.fixture-head{display:flex;justify-content:space-between;gap:14px;align-items:start}.fixture-head .teams{font-weight:850;font-size:20px;line-height:1.2}.meta{color:var(--muted);font-size:14px;font-weight:650}.final{background:linear-gradient(135deg,var(--sky-soft),#fff);border:1px solid #bcdcff;border-radius:18px;padding:16px;margin:16px 0}.final small{display:block;color:var(--sky-dark);font-weight:950;text-transform:uppercase;letter-spacing:.06em}.final strong{display:block;font-size:21px;line-height:1.3;margin:4px 0}.market-line{font-size:16px;margin:8px 0}.facts{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px}.fact{background:#f4f8fc;border-radius:14px;padding:10px}.fact b{display:block}.fact span{color:var(--muted);font-size:12px;font-weight:800;text-transform:uppercase}.rationale{margin:8px 0}.note{background:var(--caution-bg);border:1px solid var(--line);border-radius:16px;padding:12px 14px;margin:10px 0}.warn{background:var(--bad-bg);border:1px solid var(--line);border-radius:16px;padding:12px 14px;margin:10px 0}.verifier{margin:10px 0;padding:10px 12px;border:1px dashed var(--line);border-radius:14px;font-size:13px;color:var(--muted)}.verifier p{margin:4px 0}.verifier .verifier-title{font-weight:800;color:var(--ink)}
.reveal{animation:rise .7s cubic-bezier(.2,.8,.2,1) both;animation-delay:calc(var(--i,0)*55ms)}@keyframes rise{from{transform:translateY(8px)}to{transform:none}}body.paused *,body.paused *:before,body.paused *:after{animation-play-state:paused!important}.offscreen{animation-play-state:paused!important}footer{color:var(--muted);margin-top:44px;border-top:1px solid var(--line);padding-top:20px}
@media(max-width:900px){.statgrid,.tiles{grid-template-columns:repeat(2,minmax(0,1fr))}.slips,.fixtures{grid-template-columns:1fr}.facts{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:520px){main,.wrap{padding:0 14px 44px}.metrics,.facts{grid-template-columns:repeat(2,minmax(0,1fr))}.card,.tile,.panel,.slip,.fixture{padding:14px}table{font-size:12px}.hero-inner{padding:22px 14px 32px}.statgrid,.tiles{gap:10px}.stat,.tile{padding:16px}.stat b,.tile b{font-size:30px}.code{align-items:flex-start;flex-direction:column}.topbar{align-items:flex-start}.pause{padding:9px 12px}}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}*,*:before,*:after{animation-duration:.01ms!important;animation-iteration-count:1!important;transition-duration:.01ms!important}}
@media print{nav,.pause,.copy{display:none}.hero{background:#fff;color:#000}.hero p{color:#333}.card,.tile,.panel,.slip,.fixture{box-shadow:none;break-inside:avoid}details>summary{display:none}}
"""

REPORT_JS = """
const button=document.getElementById('pauseMotion');
if(button){button.addEventListener('click',()=>{const paused=document.body.classList.toggle('paused');button.textContent=paused?'Play motion':'Pause motion';button.setAttribute('aria-pressed',String(paused));});}
const observer=new IntersectionObserver(entries=>{entries.forEach(entry=>{entry.target.classList.toggle('offscreen',!entry.isIntersecting);});},{rootMargin:'120px'});
document.querySelectorAll('.reveal,.tile,.hero').forEach(el=>observer.observe(el));
document.querySelectorAll('[data-copy]').forEach(el=>{el.addEventListener('click',async()=>{try{await navigator.clipboard.writeText(el.dataset.copy);el.textContent='Copied';setTimeout(()=>{el.textContent='Copy code';},1600);}catch(e){el.textContent='Select code';}});});
"""


def public_hero(title, intro, pills):
    pill_html = "".join(
        "<span class='pill'>%s</span>" % esc(pill) for pill in pills if pill)
    return (
        "<header class='hero'><div class='hero-inner'>"
        "<div class='topbar'><div class='brand'><span class='mark'>D</span>"
        "<span>Defter</span></div>"
        "<button class='pause' id='pauseMotion' type='button' "
        "aria-pressed='false'>Pause motion</button></div>"
        "<h1>%s</h1><p>%s</p><div class='hero-meta'>%s</div>"
        "</div></header>" % (esc(title), esc(intro), pill_html))



def checklist_section():
    """Render the run checklist (plan §16) as the last section of the report.
    Reads checklist.json from the run folder (written by run_checklist.py);
    if it is missing, the section says so plainly rather than inventing one.
    The checklist is only rendered when its board fingerprint matches the
    verdicts/slips files this report was built from — a stale checklist is
    labelled as such instead of being shown as if it described this board."""
    data = load("checklist.json", None)
    if not data:
        return ("<h2 id=\"checklist\">Run checklist</h2>\n"
                "<p class=\"sub\">No checklist was generated for this run — run_checklist.py "
                "must run after booking and before the report is built (plan §16).</p>\n")
    fp = data.get("board_fingerprint") or {}
    if not fp:
        return ("<h2 id=\"checklist\">Run checklist</h2>\n"
                "<p class=\"sub\">This checklist carries no board "
                "fingerprint, so it cannot be shown as describing "
                "this board. Re-run run_checklist.py on the current "
                "board before delivery.</p>\n")
    if fp:
        stale = None
        for key, fname in (("verdicts", "verdicts.json"), ("slips", "slips.json")):
            rec = fp.get(key) or {}
            want = rec.get("sha256")
            path = os.path.join(BASE, fname)
            if not want:
                stale = f"no {key} hash recorded in the checklist"
                break
            if not os.path.exists(path):
                stale = f"{fname} is not in this run folder, so the checklist cannot be verified"
                break
            h = hashlib.sha256()
            with open(path, "rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    h.update(chunk)
            if h.hexdigest() != want:
                stale = (f"the checklist describes a different {key} board "
                         f"(recorded {rec.get('file', '?')}, hash {want[:12]}…, "
                         f"but {fname} now hashes {h.hexdigest()[:12]}…)")
                break
        if stale:
            return (f"<h2 id=\"checklist\">Run checklist</h2>\n"
                    f"<p class=\"sub\">This checklist is stale and is not shown: {esc(stale)}. "
                    f"Re-run run_checklist.py on the current board before delivery.</p>\n")
    s = data.get("summary") or {}
    colours = data.get("badge_colours") or BADGE
    rows = "".join(
        f"<tr><td>{i}</td><td><b>{esc(x.get('title', ''))}</b><br><span class='meta'>{esc(x.get('rule', ''))}</span></td>"
        f"<td><span class='badge' style='background:{colours.get(x.get('status'), '#57606a')};color:#fff'>"
        f"{esc(str(x.get('status', '?')))}</span></td>"
        f"<td>{evidence_cell(x.get('evidence'))}</td></tr>"
        for i, x in enumerate(data.get("items", []), 1))
    fp_note = ""
    return (f"<h2 id=\"checklist\">Run checklist</h2>\n"
            f"<p class=\"sub\">The run's todo list, checked off as the work was done — "
            f"{s.get('PASS', 0)} pass, {s.get('FAIL', 0)} fail, {s.get('WARN', 0)} warn, "
            f"{s.get('N/A', 0)} not applicable, {s.get('PENDING', 0)} pending. A fail on a blocking "
            f"item stops the run. Generated {esc(str(data.get('generated_at_utc', ''))[:19])}Z.{fp_note}</p>\n"
            f"<table><tr><th>#</th><th>Check</th><th>Status</th><th>Evidence</th></tr>{rows}</table>\n")


def verifier_swaps_section(date):
    """Render the engine self-check's difference log (C1, design §7) as a
    human-readable table. Reads engine_selfcheck_result_<date>.json
    first (verifier_result_<date>.json on the flag-OFF path) and
    verifier_swaps_<date>.json from the run folder; if the self-check
    did not run for this board, the section says so plainly rather than
    inventing one. Every field is escaped — record text can contain team
    and market names that must never become markup."""
    vfile = None
    verdict = None
    if date:
        for _name in ("engine_selfcheck_result_%s.json" % date,
                      "verifier_result_%s.json" % date,
                      "early_engine_selfcheck_result_%s.json" % date,
                      "early_verifier_result_%s.json" % date):
            verdict = load(_name, None)
            if verdict:
                vfile = _name
                break
    if not verdict:
        return ("<h2 id=\"verifier-swaps\">Verifier swaps</h2>\n"
                "<p class=\"sub\">The engine self-check did not run for this board — "
                "no engine_selfcheck_result file is in this run folder.</p>\n")
    log = load("verifier_swaps_%s.json" % date, None) if date else None
    records = (log or {}).get("records") or []
    n_legs = len(verdict.get("legs") or [])
    kinds = {}
    for r in records:
        kinds[r.get("kind", "?")] = kinds.get(r.get("kind", "?"), 0) + 1
    head = (f"<h2 id=\"verifier-swaps\">Verifier swaps</h2>\n"
            f"<p class=\"sub\">Engine self-check (P1 rules + P2 independent re-derivation): "
            f"{esc(verifier_headline(verdict, kinds.get('swap', 0), kinds.get('correction', 0), kinds.get('label', 0)))} "
            f"The engine never removes a leg: it swaps "
            f"a market, corrects numbers on the same market, or labels a leg.</p>\n")
    if not records:
        return head + ("<p class=\"sub\">No swaps, corrections or labels on this board — "
                       "the analysis shipped as written.</p>\n")

    def _fmt_block(b):
        if not isinstance(b, dict):
            return "—"
        parts = [f"{esc(str(b.get('market', '?')))} {esc(str(b.get('outcome', '')))}"]
        if b.get("odds") is not None:
            parts.append(f"@{fmt_odds(b['odds'])}")
        if b.get("probability") is not None:
            parts.append(f"prob {float(b['probability']) * 100:.1f}%")
        if b.get("combined_score") is not None:
            parts.append(f"score {float(b['combined_score']):.1f}")
        return " ".join(parts)

    def _fmt_delta(d):
        if not isinstance(d, dict):
            return "—"
        bits = []
        if d.get("d_probability") is not None:
            bits.append(f"prob {float(d['d_probability']) * 100:+.1f} pp")
        if d.get("d_combined_score") is not None:
            bits.append(f"score {float(d['d_combined_score']):+.1f}")
        if d.get("d_p_mm") is not None:
            bits.append(f"p_mm {float(d['d_p_mm']) * 100:+.1f} pp")
        return "; ".join(bits) if bits else "—"

    rows = "".join(
        f"<tr><td>{esc(str(r.get('fixture') or r.get('event_id', '')))}</td>"
        f"<td>{esc(str(r.get('kind', '')))} {esc(str(r.get('trigger', '')))}</td>"
        f"<td>{_fmt_block(r.get('original'))}</td>"
        f"<td>{_fmt_block(r.get('swapped') or r.get('corrected') or {'market': r.get('label', '')})}</td>"
        f"<td>{_fmt_delta(r.get('delta'))}</td>"
        f"<td>{esc(str(r.get('reason') or (r.get('evidence') or {}).get('reason', '')))}</td></tr>"
        for r in records)
    return (head + "<table><tr><th>Fixture</th><th>Kind / trigger</th><th>Original</th>"
            "<th>Swapped / corrected</th><th>Change</th><th>Why</th></tr>"
            + rows + "</table>\n")


def _slip_code(codes, slip, display=None):
    """The code for one slip from a codes map (D-21).

    Codes maps come in three keyings: the BOOKED display name
    (post-D-21 booker — the achieved name when the slip fell short,
    e.g. "4.83 odds"), the config display name (pre-D-21 and regen
    codes, e.g. "100 odds"), and the internal name (book_slips_api).
    Try them in that order — the achieved name first, because it is
    the current product's key. ``display`` is the config internal ->
    display map (None means "no config display to try" — the name
    and category keys still resolve). A missing code is "" (never
    invented).
    """
    if type(codes) is not dict or not codes:
        return ""
    slip = slip if type(slip) is dict else {}
    display = display if type(display) is dict else {}
    name = slip.get("name") if type(slip.get("name")) is str \
        else ""
    cat = slip.get("category") \
        if type(slip.get("category")) is str else ""

    def _text_code(key):
        value = codes.get(key) if type(key) is str and key \
            else None
        return value if type(value) is str and value else ""

    if _text_code(name):
        return _text_code(name)
    if _text_code(display.get(cat)):
        return _text_code(display.get(cat))
    if _text_code(cat):
        return _text_code(cat)
    # The booker may key the code by the achieved odds name
    # while the slip carries the base name, for example
    # Double Pick booked as Double Pick with achieved odds
    # in brackets. Judge those as one slip, never print a
    # booked heading without its code.
    wanted = {name, display.get(cat) or ""} - {""}
    # Bounded scan: an honest codes map holds one entry per
    # category, so a map past the bound is recorded data gone
    # wrong and must not make every card walk it whole.
    for _scan, (key, code) in enumerate(codes.items()):
        if _scan >= 512:
            break
        if type(key) is not str or len(key) > 200 \
                or type(code) is not str or not code:
            continue
        base = key
        for marker in (" (achieved ", " ("):
            if marker in base and base.endswith(" odds)"):
                base = base.split(marker, 1)[0]
                break
        if base in wanted:
            return code
    return ""


def slip_note_html(note):
    """Short reader note visible, full internal detail closed.

    Slip notes carry config history, pool counts and gate detail
    for audit. Printing them whole made the 23 Dec 2026 fresh
    report read as scattered internal text. The first short
    sentence stays visible. The full note stays available in a
    closed details element, never deleted.
    """
    text = " ".join(str(note or "").split())
    if len(text) <= 360:
        return f"<br><span class='meta'>{esc(text)}</span>"
    first = text.split(". ", 1)[0].strip()
    if len(first) > 280:
        first = first[:277].rstrip() + "..."
    elif not first.endswith("."):
        first += "."
    return (f"<br><span class='meta'>{esc(first)}</span>"
            "<details><summary>Slip detail</summary>"
            f"<p class='meta'>{esc(text)}</p></details>")


def _joint_pct(value):
    number = _finite_number(value)
    if number is None or not 0 <= number <= 1:
        return "not available"
    if _p2 is not None:
        return _p2.fmt_pct(number)
    return "%.1f%%" % (100.0 * number)


# Report 51 surface, lane 4867, slice F of the 51 live plan
# (Peter, 28 Dec 2026): the report presents every slip category,
# Oracle native 25, GOAT core 13, GOAT optional 8, Best 40 five.
# Feeling Lucky stays separate on WhatsApp only. At the landing
# slot this list is reconciled to the one shared 51 contract
# from slice A, never kept as a second source of truth.
# Booking class: eligible rows may carry a booked code and its
# SportyBet link after exact reload. Peter ruled 1 Jan 2027
# that NONSENIOR and TOP39_PRICE_ONLY book like every other
# row; no print-only or benchmark row remains in this contract.
REPORT51_CONTRACT = (
    ("STATS_BEST", "Stats Best 40", "oracle_native", "eligible"),
    ("STATS_BEST_TOP5", "Stats Best 40 (Top 5)", "oracle_native",
     "eligible"),
    ("STATS_BEST_TOP10", "Stats Best 40 (Top 10)", "oracle_native",
     "eligible"),
    ("STATS_GOALS", "Stats: Goals", "oracle_native", "eligible"),
    ("STATS_BTTS", "Both teams to score (BTTS)", "oracle_native",
     "eligible"),
    ("STATS_TEAM_GOALS", "Stats: Team goals", "oracle_native",
     "eligible"),
    ("STATS_RESULT_HANDICAP", "Stats: Result & handicap",
     "oracle_native", "eligible"),
    ("STATS_HALVES", "Stats: Halves", "oracle_native", "eligible"),
    ("STATS_CORRECT_SCORE", "Stats: Correct score",
     "oracle_native", "eligible"),
    ("STATS_CORNERS", "Stats: Corners", "oracle_native",
     "eligible"),
    ("STATS_CARDS", "Stats: Cards", "oracle_native", "eligible"),
    ("STATS_SHOTS", "Stats: Shots", "oracle_native", "eligible"),
    ("STATS_FOULS", "Stats: Fouls", "oracle_native", "eligible"),
    ("STATS_OFFSIDES", "Stats: Offsides", "oracle_native",
     "eligible"),
    ("STATS_PLAYER_SHOTS", "Stats: Player shots", "oracle_native",
     "eligible"),
    ("LADDER_OVER15", "Ladder: Over 1.5 goals", "oracle_native",
     "eligible"),
    ("LADDER_OVER25", "Ladder: Over 2.5 goals", "oracle_native",
     "eligible"),
    ("LADDER_WEH", "Ladder: Either team to win a half",
     "oracle_native", "eligible"),
    ("STATS_TOP20", "Top 20", "oracle_native", "eligible"),
    ("STATS_ODDS100", "100 odds target", "oracle_native",
     "eligible"),
    ("STATS_ODDS1000", "1,000 odds target", "oracle_native",
     "eligible"),
    ("MORNING_KO", "Morning kickoffs", "oracle_native",
     "eligible"),
    ("EVENING_KO", "Evening kickoffs", "oracle_native",
     "eligible"),
    ("NONSENIOR", "Women's, youth & reserve", "oracle_native",
     "eligible"),
    ("TOP39_PRICE_ONLY", "Top best 40 (price only)",
     "oracle_native", "eligible"),
    ("three_odds", "3 odds", "goat_core", "eligible"),
    ("lottery_ticket", "Lottery ticket", "goat_core", "eligible"),
    ("steady_2", "Double Pick", "goat_core", "eligible"),
    ("steady_5", "Steady 5", "goat_core", "eligible"),
    ("bold_10", "Bold 10", "goat_core", "eligible"),
    ("bold_20", "Bold 20", "goat_core", "eligible"),
    ("long_50", "Long 50", "goat_core", "eligible"),
    ("long_100", "Long 100+", "goat_core", "eligible"),
    ("goal_rush", "Goal Rush", "goat_core", "eligible"),
    ("corners_10", "Corners Rush 10", "goat_core", "eligible"),
    ("banker_treble", "Banker Treble", "goat_core", "eligible"),
    ("single_pick", "Single Pick", "goat_core", "eligible"),
    ("singles_basket", "Singles Basket", "goat_core", "eligible"),
    ("three_odds_enhanced", "3.0 Odds Enhanced", "goat_optional",
     "eligible"),
    ("halves_10", "Halves 10", "goat_optional", "eligible"),
    ("value_picks", "Value Picks", "goat_optional", "eligible"),
    ("clean_sheet", "Clean Sheet", "goat_optional", "eligible"),
    ("ev_plus_six", "EV+ Six", "goat_optional", "eligible"),
    ("xg_10", "xG 10", "goat_optional", "eligible"),
    ("nonsenior", "NONSENIOR", "goat_optional", "eligible"),
    ("overnight", "Overnight", "goat_optional", "eligible"),
    ("oracle_best_40", "Oracle only Best 40", "best_40",
     "eligible"),
    ("goat_best_40", "GOAT only Best 40", "best_40", "eligible"),
    ("oracle_goat_best_40", "Oracle and GOAT Best 40", "best_40",
     "eligible"),
    ("agreement_best_40", "Oracle and GOAT Agreement 40",
     "best_40", "eligible"),
    ("arbiter_best_40", "Arbiter Best 40", "best_40", "eligible"),
)
_REPORT51_BY_CATEGORY = {row[0]: row for row in REPORT51_CONTRACT}
_REPORT51_NEVER_BOOK = {
    row[0]: row[3] for row in REPORT51_CONTRACT if row[3] != "eligible"}
_REPORT51_NEVER_BY_FOLDED = {
    row[0].casefold(): row for row in REPORT51_CONTRACT
    if row[3] != "eligible"}
_REPORT51_NEVER_BY_DISPLAY = {
    row[1].casefold(): row for row in REPORT51_CONTRACT
    if row[3] != "eligible"}
_REPORT51_BY_DISPLAY = {
    row[1].casefold(): row for row in REPORT51_CONTRACT}
# Case folded contract lookup, with collisions removed. The one
# collision is nonsenior: native NONSENIOR and GOAT nonsenior
# are separate eligible rows, so case alone can never decide it.
_REPORT51_BY_FOLDED = {}
for _contract_row in REPORT51_CONTRACT:
    _folded = _contract_row[0].casefold()
    _REPORT51_BY_FOLDED[_folded] = (
        None if _folded in _REPORT51_BY_FOLDED else _contract_row)
# Bounds for recorded data (lane 4895). An honest board holds
# 51 contract rows, at most 50 legs on one slip by the site
# cap, and a handful of unknown rows. Anything past these
# bounds is named as omitted or truncated, never rendered
# whole and never dropped silently.
_REPORT51_MAX_SCAN = 500
_REPORT51_MAX_UNKNOWN = 50
_REPORT51_MAX_LEGS = 50
_REPORT51_MAX_ODDS = 1e15


def _report51_bounded_text(value, fallback="", limit=160):
    """Bounded plain text for a report row field, never a crash.

    Recorded slip rows are data, not trusted copy. A non text or
    unbounded value falls back instead of echoing into the report.
    """
    if type(value) is not str:
        return fallback
    text = " ".join(value.split())
    return text[:limit] if text else fallback


def _report51_bounded_chance(value):
    """A Best 40 origin chance or gap as a bounded number.

    Chances and the agreement gap are probabilities, so only a
    finite number from 0 to 1 counts. A recorded string, a bool,
    NaN, an infinity or an out of range number is not a chance
    and returns None, so it can never print as one.
    """
    if type(value) not in (int, float):
        return None
    number = _finite_number(value)
    if number is None or not 0 <= number <= 1:
        return None
    return number


def _report51_chance_text(value):
    """Printed form of a bounded chance, blank when not bounded.

    At least two decimal places print, so 0.81 stays 0.81, and
    up to four print, so a small gap is not rounded to zero.
    """
    number = _report51_bounded_chance(value)
    if number is None:
        return ""
    text = f"{number:.4f}".rstrip("0")
    if text.endswith("."):
        text += "00"
    elif len(text.rsplit(".", 1)[1]) == 1:
        text += "0"
    return text


def _report51_resolve_category(category, name=""):
    """The contract row a recorded category and name prove.

    Exact category first, so GOAT nonsenior and native
    NONSENIOR stay separate rows, both eligible since Peter
    ruled 1 Jan 2027 that the native row books. The ambiguous
    nonsenior case variant resolves by display name: the
    native display proves the native row, NONSENIOR proves
    GOAT, and no display proof fails closed to no row.
    """
    name_fold = " ".join(name.split()).casefold() \
        if type(name) is str else ""
    never_by_name = _REPORT51_NEVER_BY_DISPLAY.get(name_fold)
    if type(category) is str and category:
        exact = _REPORT51_BY_CATEGORY.get(category)
        if exact is None and category != category.strip():
            # A padded variant is not exact identity: when the
            # display name proves the folded-collision partner
            # row, that row wins over the stripped spelling.
            by_name = _REPORT51_BY_DISPLAY.get(name_fold)
            stripped = _REPORT51_BY_CATEGORY.get(
                category.strip())
            if by_name is not None and stripped is not None \
                    and by_name[0].casefold() \
                    == stripped[0].casefold() \
                    and by_name[0] != stripped[0]:
                return by_name
            exact = stripped
        if exact is not None:
            if exact[3] == "eligible" and never_by_name is not None \
                    and exact[0].casefold() \
                    == never_by_name[0].casefold():
                return never_by_name
            return exact
        folded = category.strip().casefold()
        never = _REPORT51_NEVER_BY_FOLDED.get(folded)
        if never is not None:
            if folded == "nonsenior" and name_fold == "nonsenior":
                return _REPORT51_BY_CATEGORY["nonsenior"]
            return never
        row = _REPORT51_BY_FOLDED.get(folded)
        if row is not None:
            return row
        # Folded collision (nonsenior): display name decides
        # between the native and GOAT rows, never case alone.
        by_name = _REPORT51_BY_DISPLAY.get(name_fold)
        if by_name is not None and \
                by_name[0].casefold() == folded:
            return by_name
        return never_by_name
    # A legacy row with no category at all proves identity
    # by its exact contract display name. A row carrying an
    # unknown category never takes an eligible row by name.
    return _REPORT51_BY_DISPLAY.get(name_fold)


def _report51_never_book_state(category, name=""):
    """Print only or benchmark state for a row, else None."""
    row = _report51_resolve_category(category, name)
    if row is not None and row[3] != "eligible":
        return row[3]
    return None


def _report51_safe_row(row, contract_row=None):
    """One slip row rebuilt from an exact field allowlist.

    Honest rows keep the fields slip_table reads. Extra recorded
    fields never ride through unbounded (lane 4928), hostile
    subclass shapes fail closed before any method or length
    read, and legs stop at the 50 leg site cap with truncation
    named in the note.
    """
    row = row if type(row) is dict else {}
    if contract_row is not None:
        category = contract_row[0]
    else:
        raw_category = row.get("category")
        category = raw_category.strip() \
            if type(raw_category) is str \
            and len(raw_category.strip()) <= 80 else ""
    fallback_name = contract_row[1] if contract_row else "Slip"
    legs = row.get("legs")
    legs = legs if type(legs) in (list, tuple) else []
    summaries = row.get("leg_summaries")
    summaries = summaries if type(summaries) in (list, tuple) \
        else []
    safe_legs = []
    for leg in legs[:_REPORT51_MAX_LEGS]:
        if type(leg) is not dict:
            # Keep the leg count honest, carry no fields.
            safe_legs.append({})
            continue
        safe_leg = {}
        for field in ("eventId", "market", "outcome",
                      "specifier"):
            value = leg.get(field)
            if type(value) is str and len(value) <= 200:
                safe_leg[field] = value
            elif type(value) is int and abs(value) <= 10 ** 18:
                safe_leg[field] = value
        for field in ("odds", "probability", "confidence"):
            number = _finite_number(leg.get(field))
            if number is not None:
                safe_leg[field] = number
        # Best 40 origin chances and gap ride only as bounded
        # numbers from 0 to 1, so the agreement card can print
        # both chances and the gap without echoing recorded text.
        for field in ("goat_probability", "oracle_probability",
                      "agreement_gap"):
            number = _report51_bounded_chance(leg.get(field))
            if number is not None:
                safe_leg[field] = number
        origin = leg.get("engine_origin")
        if type(origin) is str and len(origin) <= 40:
            safe_leg["engine_origin"] = origin
        if leg.get("agreement_stamped") is True:
            safe_leg["agreement_stamped"] = True
        safe_legs.append(safe_leg)
    hit_rate = _finite_number(row.get("hit_rate"))
    combined = _finite_number(row.get("combined_odds"))
    note = _report51_bounded_text(row.get("note"), "", 300)
    if len(legs) > _REPORT51_MAX_LEGS \
            or len(summaries) > _REPORT51_MAX_LEGS:
        truncated = ("Leg list truncated at %d legs for this "
                     "report. The recorded row held more."
                     % _REPORT51_MAX_LEGS)
        note = (note + " " + truncated).strip() if note \
            else truncated
    joint = row.get("joint_honesty")
    safe_joint = None
    if type(joint) is dict:
        safe_joint = {}
        for field in ("naive_joint",
                      "dependence_adjusted_joint",
                      "conservative_lower_bound_joint"):
            number = _finite_number(joint.get(field))
            if number is not None:
                safe_joint[field] = number
        for field in ("rho_source", "status"):
            text = _report51_bounded_text(joint.get(field), "", 80)
            if text:
                safe_joint[field] = text
        if not safe_joint:
            safe_joint = None
    index = row.get("report51_recorded_index")
    return {
        "category": category,
        "name": _report51_bounded_text(
            row.get("name"), fallback_name),
        "legs": safe_legs,
        "leg_summaries": [
            _report51_bounded_text(item, "", 240)
            for item in summaries[:_REPORT51_MAX_LEGS]],
        "hit_rate": hit_rate if hit_rate is not None
        and 0 <= hit_rate <= 1 else None,
        "combined_odds": combined if combined is not None
        and 0 < combined <= _REPORT51_MAX_ODDS else None,
        "empty_reason": _report51_bounded_text(
            row.get("empty_reason"), "", 300) or None,
        "note": note[:300],
        "standing_code": row.get("standing_code") is True,
        "joint_honesty": safe_joint,
        "report51_recorded_index": index
        if type(index) is int
        and 1 <= index <= _REPORT51_MAX_SCAN else None,
        "report51_filled": row.get("report51_filled") is True,
    }


def _report51_row_fullness(safe):
    """Honest fullness of a safe row, for duplicate preference.

    A leg counts only when it carries a field. Placeholder legs
    kept for an honest count in the safe row carry none, so a
    duplicate padded with junk legs can never look fuller than
    a thin honest row (lane 4979). Summaries break the next tie.
    """
    honest_legs = sum(1 for leg in safe["legs"] if leg)
    honest_summaries = sum(
        1 for item in safe["leg_summaries"] if item)
    return (honest_legs, honest_summaries)


def _featured12_report_safe(verdicts, regen_time=None):
    """Featured 12 strict positive-EV view for the rendered report.

    Additive beside the adopted 51 only: reads the same verdicts and
    never edits, filters or replaces an adopted slip. The builder
    rejects missing named sharp odds, missing de-vig lists, negative
    EV, thin data, unsupported audits, banned markets and stale
    kickoffs fail-closed, so an empty Featured 12 is lawful. Any
    failure is isolated so the adopted 51 rows always render.
    """
    try:
        return slip_builder._featured12_safe(
            verdicts or [], regen_time=regen_time)
    except Exception as exc:
        return {"slips": [], "status": "UNAVAILABLE",
                "error": type(exc).__name__}


def featured12_section(verdicts=None, regen_time=None, board=None):
    """Featured 12 HTML, rendered first in the codes section."""
    if board is None:
        board = _featured12_report_safe(verdicts, regen_time=regen_time)
    try:
        import featured12_builder as _featured12
        return _featured12.render_featured12_html(board)
    except Exception as exc:
        return ('<section class="featured12"><h2>Featured 12</h2>'
                '<p>Featured 12 unavailable this run (%s).</p>'
                '</section>' % esc(type(exc).__name__))


def codes_section_html(slips, codes, display=None, booked_names=None,
                       verdicts=None, booked_entries=None,
                       cancelled_codes=None, regen_time=None,
                       featured12_board=None):
    """Rendered codes body: Featured 12 first, then the adopted 51."""
    if featured12_board is None:
        featured12_board = _featured12_report_safe(
            verdicts or [], regen_time=regen_time)
    return (featured12_section(board=featured12_board)
            + slip_table(
                ensure_report51_slips(slips), codes, display,
                booked_names=booked_names, verdicts=verdicts,
                booked_entries=booked_entries,
                cancelled_codes=cancelled_codes))


def ensure_report51_slips(slips):
    """The 51 report rows, in contract layer order, plus unknowns.

    A contract category missing from the slips record gets an
    honest empty row with a plain reason and no legs, so Oracle
    native and Best 40 names are never silently dropped from
    the report. Nothing is invented: a filled row is marked
    filled and carries no code and no link from any source,
    and a booked row that arrives in the record renders
    through slip_table with its exact SportyBet link. Recorded
    rows carry their original recorded position, so a numeric
    index code resolves to the recorded slip it named and
    never shifts onto a filled row (lane 4891). Unknown extra
    rows are kept after the 51 up to a bound, with any excess
    named in one omission row. A duplicate contract row
    prefers the row with more honest legs, then more honest
    summaries, and names the duplicate count in its note.
    """
    incoming = slips if type(slips) in (list, tuple) else []
    omitted = max(0, len(incoming) - _REPORT51_MAX_SCAN)
    found = {}
    duplicates = Counter()
    unknown = []
    for position, row in enumerate(
            incoming[:_REPORT51_MAX_SCAN], 1):
        if type(row) is not dict:
            omitted += 1
            continue
        contract_row = _report51_resolve_category(
            row.get("category"), row.get("name"))
        if contract_row is None:
            if len(unknown) < _REPORT51_MAX_UNKNOWN:
                safe = _report51_safe_row(row)
                safe["report51_filled"] = False
                # Recorded position is assigned here, never
                # trusted from input data (lane 4928).
                safe["report51_recorded_index"] = position
                unknown.append(safe)
            else:
                omitted += 1
            continue
        category = contract_row[0]
        safe = _report51_safe_row(row, contract_row)
        safe["report51_filled"] = False
        safe["report51_recorded_index"] = position
        if row.get("category") != category:
            variant = ("Category identity was a near match and "
                       "was treated as this contract row.")
            safe["note"] = (safe["note"] + " " + variant).strip() \
                if safe["note"] else variant
            safe["note"] = safe["note"][:300]
        if category in found:
            duplicates[category] += 1
            # A booked duplicate must not print a thinner
            # card under its code: the fuller honest row
            # wins, first row kept on a tie (lane 4928).
            # Fullness counts honest legs and summaries only,
            # never placeholder legs (lane 4979).
            if _report51_row_fullness(safe) \
                    > _report51_row_fullness(found[category]):
                found[category] = safe
        else:
            found[category] = safe
    rows = []
    for category, display, layer, booking in REPORT51_CONTRACT:
        row = found.get(category)
        if row is None:
            if booking == "print_only":
                reason = ("Print only. No code and no SportyBet "
                          "link for this row.")
            elif booking == "benchmark":
                reason = ("Price benchmark only. No code and no "
                          "SportyBet link for this row.")
            else:
                reason = ("Not populated on this board yet. No "
                          "slip has been invented for this "
                          "category.")
            row = {
                "category": category,
                "name": display,
                "legs": [],
                "leg_summaries": [],
                "hit_rate": None,
                "combined_odds": None,
                "empty_reason": reason,
                "note": "",
                "report51_layer": layer,
                "report51_state": booking,
                "report51_filled": True,
                "report51_recorded_index": None,
            }
        else:
            row = dict(row)
            row["report51_layer"] = layer
            row["report51_state"] = booking
            if duplicates.get(category):
                note = ("%d duplicate row%s for this category "
                        "in the slips record, shown once."
                        % (duplicates[category],
                           "s" if duplicates[category] != 1 else ""))
                row["note"] = (row["note"] + " " + note).strip() \
                    if row.get("note") else note
                row["note"] = row["note"][:300]
        rows.append(row)
    omission = []
    if omitted:
        omission.append({
            "category": "",
            "name": "Additional recorded slips omitted",
            "legs": [],
            "leg_summaries": [],
            "hit_rate": None,
            "combined_odds": None,
            "empty_reason": (
                "%d recorded slip row%s omitted from this "
                "report surface bound. No slip has been "
                "invented for the omitted rows."
                % (omitted, "s were" if omitted != 1 else " was")),
            "note": "",
            "report51_layer": "unknown",
            "report51_state": "unknown",
            "report51_filled": True,
            "report51_recorded_index": None,
        })
    return rows + unknown + omission


def _safe_market_name(verdict):
    """Display market name for a recorded verdict, never a crash."""
    try:
        return _display_market_name(
            verdict.get("market"), verdict.get("specifier"))
    except Exception:
        return _report51_bounded_text(verdict.get("market"), "", 80)

def slip_table(slips, codes, display=None, booked_names=None,
               verdicts=None, booked_entries=None,
               cancelled_codes=None):
    # D-21: when the caller does not pass the config display map
    # (e.g. a direct call), load it here so the achieved-name ->
    # config-display -> internal resolution still works. Fail open:
    # without it the name and category keys still resolve.
    if display is None:
        try:
            display = slip_builder.display_map(slip_builder.load_config())
        except Exception:
            display = {}
    display = display if type(display) is dict else {}
    booked_names = booked_names if type(booked_names) is dict \
        else {}
    rows = []
    codes_missing = codes is None
    codes = codes if type(codes) is dict else {}
    codes_excess = max(0, len(codes) - 512)
    if codes_excess:
        # The head names entries past the bound as omitted
        # from code lookup, so every lookup below reads only
        # the first 512 entries. A direct name keyed code
        # past the bound must not link while the head says
        # it was omitted (lane 4979).
        bounded_codes = {}
        for _scan, (_key, _value) in enumerate(codes.items()):
            if _scan >= 512:
                break
            bounded_codes[_key] = _value
        codes = bounded_codes
    # Recorded inputs are bounded before rendering (lane 4895):
    # one corrupt record must never crash the table, echo
    # unbounded, or make the report walk a hostile list whole.
    raw_slips = slips if type(slips) in (list, tuple) else []
    omitted_cards = max(0, len(raw_slips) - 102)
    safe_slips = []
    for row in raw_slips[:102]:
        if type(row) is not dict:
            omitted_cards += 1
            continue
        contract_row = _report51_resolve_category(
            row.get("category"), row.get("name"))
        safe_slips.append(_report51_safe_row(row, contract_row))
    # A numeric index claimed by two rows is contested input
    # data: neither row takes that code (lane 4928). Every
    # row claims its effective index, the recorded marker
    # when present and its fallback position when absent, so
    # one forged marker beside a legacy row at that position
    # is contested too and never duplicates the code onto
    # both cards (lane 4979). Filled rows claim nothing.
    _index_claims = Counter(
        row["report51_recorded_index"]
        if row["report51_recorded_index"] is not None
        else position
        for position, row in enumerate(safe_slips, 1)
        if not row["report51_filled"])
    contested_indexes = {
        index for index, count in _index_claims.items()
        if count > 1}
    present_categories = {
        row["category"] for row in safe_slips if row["category"]}
    byid = {}
    for verdict in (verdicts if type(verdicts) in (list, tuple)
                    else [])[:5000]:
        if type(verdict) is not dict:
            continue
        event_id = verdict.get("eventId")
        # Integer identity is bounded by value, the same bound
        # safe legs use, never by text length: converting a
        # huge integer to text crashes the table (lane 4979).
        if (type(event_id) is str and len(event_id) <= 80) \
                or (type(event_id) is int
                    and abs(event_id) <= 10 ** 18):
            byid.setdefault(event_id, verdict)
    cancelled_upper = {
        code.strip().upper()
        for code in (cancelled_codes
                     if type(cancelled_codes)
                     in (list, tuple, set) else [])
        if type(code) is str and code.strip()
        and len(code.strip()) <= 80}
    raw_entries = booked_entries \
        if type(booked_entries) in (list, tuple) else []
    entries_excess = max(0, len(raw_entries) - 512)
    entries = []
    for entry in raw_entries[:512]:
        if type(entry) is not dict:
            continue
        contract_row = _report51_resolve_category(
            entry.get("category"), entry.get("display_name"))
        category = contract_row[0] if contract_row else (
            entry.get("category").strip()
            if type(entry.get("category")) is str
            and len(entry.get("category").strip()) <= 80 else "")
        status = entry.get("status")
        cancelled = entry.get("cancelled") is True or (
            type(entry.get("cancelled")) is int
            and entry.get("cancelled") == 1) or (
            type(status) is str
            and status.strip().lower() in (
                "cancelled", "canceled", "superseded"))
        entries.append((category, contract_row, cancelled, entry))
        if cancelled and type(entry.get("code")) is str:
            for part in entry["code"].split(","):
                if part.strip() and len(part.strip()) <= 80:
                    cancelled_upper.add(part.strip().upper())

    def _code_parts(value):
        """Valid recorded code parts, deduped, shape checked.

        A forged codes map value fails closed by shape and
        never crashes the table or echoes into it (lane 4891).
        Only text codes count. A number dressed as a code is
        not a booking response.
        """
        parts = []
        seen = set()
        if type(value) is not str or len(value) > 4096:
            return parts
        for part in value.split(","):
            part = part.strip()
            if not part or part.upper() in seen:
                continue
            try:
                booking_links.validate_share_code(part)
            except ValueError:
                continue
            seen.add(part.upper())
            parts.append(part)
        return parts

    # Lane 4867, narrowed lane 4895: a code planted on a print
    # only or benchmark booked entry must not leak onto another
    # row through a shared display name, for example native
    # NONSENIOR beside GOAT nonsenior. Strip those codes only
    # when no eligible booked entry claims the same code, so
    # an identical set alias claimed by an eligible row keeps
    # its link instead of losing it to the planted entry.
    eligible_claimed = {
        part.upper()
        for _category, contract_row, cancelled, entry in entries
        if not cancelled and contract_row is not None
        and contract_row[3] == "eligible"
        for part in _code_parts(entry.get("code"))}
    never_book_codes = {
        part.upper()
        for _category, contract_row, _cancelled, entry in entries
        if contract_row is not None and contract_row[3] != "eligible"
        for part in _code_parts(entry.get("code"))
        if part.upper() not in eligible_claimed}

    def live_code(value):
        return ", ".join(
            part for part in _code_parts(value)
            if part.upper() not in cancelled_upper
            and part.upper() not in never_book_codes)

    def alias_code(value):
        """(code, invalid_count) for a recorded code value.

        Alias and basket alias entries are recorded data, not a
        fresh booking response, so one corrupt part must never
        crash the whole report table through codes_html
        validation (lane 4699). Valid parts keep their exact
        link, deduped in order so one exact code renders once
        with count one. Dedupe is case insensitive, first
        spelling kept, because cancelled matching already
        treats codes that way (lane 4724). Invalid parts are
        counted and named by shape only in the card note,
        never echoed or linked. Cancelled parts stay
        unlinked, as live_code drops them.
        """
        if type(value) is not str or len(value) > 4096 \
                or not value.strip():
            return "", 1 if value else 0
        raw_parts = [part.strip() for part in value.split(",")
                     if part.strip()]
        valid = [part for part in _code_parts(value)
                 if part.upper() not in cancelled_upper
                 and part.upper() not in never_book_codes]
        invalid = len({part.upper() for part in raw_parts
                       if part.upper() not in cancelled_upper
                       and part.upper() not in never_book_codes}
                      - {part.upper() for part in valid})
        return ", ".join(valid), invalid

    # An alias entry stays even when its recorded code is
    # corrupt, so the disclosure and the invalid shape
    # note still render instead of vanishing (lane 4699).
    def _is_alias_entry(entry):
        alias_of = entry.get("alias_of")
        return entry.get("code_claim") is False or (
            type(alias_of) is str and bool(alias_of.strip()))

    def _entry_honesty(entry):
        # Honestly booked beats alias, alias beats corrupt, so
        # a first corrupt alias entry never blocks the honest
        # booked entry behind it (lane 4928).
        if live_code(entry.get("code")) \
                and not _is_alias_entry(entry):
            return 2
        if live_code(entry.get("code")):
            return 1
        return 0

    booked_by_category = {}
    for category, _contract_row, cancelled, entry in entries:
        if not category or cancelled or not (
                live_code(entry.get("code"))
                or _is_alias_entry(entry)):
            continue
        existing = booked_by_category.get(category)
        if existing is None or _entry_honesty(entry) \
                > _entry_honesty(existing):
            booked_by_category[category] = entry
    # One name, one code, one copy control (lane 5956). Every
    # booked category card carries its SportyBet load link,
    # alias cards included, but the copy control belongs to
    # the canonical code claim in this table.
    _slip_categories = {
        s.get("category") for s in safe_slips
        if isinstance(s, dict)}
    _canonical_copy_codes = set()

    def _claim_copy_codes(value):
        valid, _invalid = alias_code(
            value if isinstance(value, str) else "")
        for part in booking_links.split_codes(valid):
            _canonical_copy_codes.add(part.upper())

    for _category, _entry in booked_by_category.items():
        if (_entry.get("code_claim") is False
                or _entry.get("alias_of")):
            continue
        if (_category in _slip_categories
                or (_category.startswith("singles_basket")
                    and "singles_basket" in _slip_categories)):
            _claim_copy_codes(_entry.get("code"))
    for _slip in safe_slips:
        if not isinstance(_slip, dict):
            continue
        _entry = booked_by_category.get(
            _slip.get("category")) or {}
        if (_entry.get("code_claim") is False
                or _entry.get("alias_of")):
            continue
        if _slip.get("category") == "singles_basket":
            for _value in booking_links.numbered_basket_values(
                    codes):
                _claim_copy_codes(
                    _value if isinstance(_value, str) else "")
        else:
            _claim_copy_codes(
                _slip_code(codes, _slip, display))
    _copy_rendered = set()
    for i, s in enumerate(safe_slips, 1):
        code = ""
        # Print only, benchmark, and filled missing rows never
        # carry a code or link, even if recorded data plants
        # one (lanes 4867 and 4895).
        _never_book = _report51_never_book_state(
            s.get("category"), s.get("name"))
        _filled = s["report51_filled"]
        _blocked = bool(_never_book) or _filled
        _alias_entry = {} if _blocked else (
            booked_by_category.get(s.get("category")) or {})
        _is_alias = _is_alias_entry(_alias_entry)
        _basket_alias_entries = [] if _blocked else [
            entry for category, _row, cancelled, entry in entries
            if not cancelled
            and s.get("category") == "singles_basket"
            and category.startswith("singles_basket")
            and _is_alias_entry(entry)]
        _basket_omitted = max(
            0, len(_basket_alias_entries) - 51)
        _basket_alias_entries = _basket_alias_entries[:51]
        _alias_invalid = 0
        _booked_invalid = 0
        if not _is_alias and not _blocked:
            # D-21: resolve across the three codes-map keyings
            # (achieved name, config display name, internal
            # name). The numeric index is the last resort and
            # names the recorded slip position, never the
            # contract position after filled rows are inserted.
            # Each source partitions valid from corrupt parts:
            # first source with a valid code wins, corrupt
            # parts count for the card note (lane 4956).
            _booked_entry = booked_by_category.get(
                s.get("category")) or {}
            _sources = []
            if s.get("category") != "singles_basket":
                _sources.append(_booked_entry.get("code"))
            # Display name proves identity only for its own
            # contract row. An unknown row named Lottery
            # ticket, or a lottery row named with another
            # category display, never takes that code by
            # name (lane 4928).
            _name_row = _REPORT51_BY_DISPLAY.get(
                " ".join(s["name"].split()).casefold())
            _lookup = s
            _lookup_display = display
            if _name_row is not None and _name_row[0] \
                    != s.get("category") and (
                    _name_row[3] != "eligible"
                    or _name_row[0] in present_categories):
                _lookup = dict(s, name="")
            _display_name = display.get(s.get("category"))
            if type(_display_name) is str:
                _display_row = _REPORT51_BY_DISPLAY.get(
                    " ".join(_display_name.split()).casefold())
                if _display_row is not None \
                        and _display_row[0] \
                        != s.get("category") and (
                        _display_row[3] != "eligible"
                        or _display_row[0]
                        in present_categories):
                    _lookup_display = {
                        key: value for key, value
                        in display.items()
                        if key != s.get("category")}
            _sources.append(_slip_code(
                codes, _lookup, _lookup_display))
            _index = s["report51_recorded_index"]
            if _index is None:
                _index = i
            if _index not in contested_indexes:
                _sources.append(codes.get(str(_index)))
            if s.get("category") == "singles_basket":
                # Numeric order, 2 before 10, through the
                # shared booking links helper (lane 4956).
                # Exact type filtering first keeps hostile
                # key shapes out of the helper.
                _numbered = booking_links.numbered_basket_values({
                    key: value for key, value in codes.items()
                    if type(key) is str
                    and type(value) is str and value})
                if _numbered:
                    _sources = [", ".join(_numbered)]
            for _source in _sources:
                _valid_code, _invalid = alias_code(_source)
                _booked_invalid += _invalid
                if _valid_code:
                    code = _valid_code
                    break
        if _blocked:
            _is_alias = False
            _basket_alias_entries = []
            code = ""
        if _is_alias and not code:
            # Peter, 28 Dec 2026: every slip category card
            # carries its SportyBet click-to-book link. An
            # alias category claims no second code, but the
            # canonical exact code is still the code its
            # reader books, so resolve it for the link.
            code, _alias_invalid = alias_code(
                _alias_entry.get("code"))
        if _basket_alias_entries and not code:
            code, _basket_invalid = alias_code(", ".join(
                entry["code"]
                for entry in _basket_alias_entries
                if type(entry.get("code")) is str
                and entry["code"]))
            _alias_invalid += _basket_invalid
        hit = fmt_hitrate(s["hit_rate"])
        below = s["hit_rate"] is not None and s["hit_rate"] < 0.01 and len(s["legs"]) > 1
        # NE27: the code cell must never show a "not booked yet"
        # placeholder for a slip that HAS a code. A standing-code row
        # (empty pool, already booked) shows its code with a label; a
        # legged slip with no code yet says so in accurate wording — no
        # stale 06:00 reference, since this board may be delivered at
        # any hour (the regen board went out at ~14:00 WAT).
        if _never_book:
            code_cell = "<i>%s</i>" % esc(
                "Print only. No code and no SportyBet link for "
                "this row." if _never_book == "print_only" else
                "Price benchmark only. No code and no SportyBet "
                "link for this row.")
        elif _is_alias or (_basket_alias_entries and not code):
            _disclosure = _report51_bounded_text(
                _alias_entry.get("alias_disclosure"), "", 300) \
                or _report51_bounded_text(" ".join(
                    entry.get("alias_disclosure")
                    for entry in _basket_alias_entries[:3]
                    if type(entry.get("alias_disclosure"))
                    is str), "", 300)
            code_cell = "<i>%s</i>" % esc(
                _disclosure
                or "Alias disclosure only. This category has the "
                   "identical leg set as the canonical category and "
                   "is not a separate category claim.")
            # Alias card carries the canonical SportyBet code
            # and load link, Peter 28 Dec 2026: identical leg
            # set, one code, still clickable from this card.
            # The code variable already resolves the alias and
            # basket alias entries above, so one link renders.
            if code:
                code_cell += "<br>" + booking_links.codes_html(code)
            if _alias_invalid:
                code_cell += (
                    "<br><i>%d recorded alias code%s not a valid "
                    "booking code shape and not linked.</i>"
                    % (_alias_invalid,
                       "s are" if _alias_invalid != 1 else " is"))
        elif s.get("standing_code") and code:
            code_cell = (booking_links.codes_html(code, bold=True)
                         + " <i>Standing code. It was already booked, "
                           "and no legs from it are in this board "
                           "pool.</i>")
        elif code:
            # A booked code wins over the empty legs branch.
            # The booking pool can book a category whose
            # slips record carries zero legs, and printing
            # No code beside a booked code fails the card
            # honesty check and misleads the reader.
            code_cell = booking_links.codes_html(code)
        elif _booked_invalid:
            code_cell = (
                "<i>%d recorded code%s not a valid booking code "
                "shape and not linked.</i>"
                % (_booked_invalid,
                   "s are" if _booked_invalid != 1 else " is"))
        elif len(s["legs"]) == 0:
            code_cell = "<i>%s</i>" % esc(
                board_presentation.plain_empty_reason(
                    s.get("empty_reason"), s.get("category"),
                    s.get("name")))
        else:
            code_cell = ("<i>Code not yet booked. This table updates "
                         "once booking completes.</i>")
        # Slip checks stay plain. Raw builder notes, joint maths and
        # overlap diagnostics remain in source data and Checks, not
        # scattered through every slip card in internal language.
        note_lines = []
        if below:
            note_lines.append(
                "High risk ticket. Estimated chance is below 1%, "
                "so it is listed for the record.")
        labels = board_presentation.slip_label_lines(
            s.get("category"), s.get("name"))
        labels = [label for label in labels
                  if isinstance(label, str)] \
            if isinstance(labels, (list, tuple)) else []
        if any(label.startswith("Slip Score") for label in labels):
            note_lines.append(
                "Slip Score is still being measured. Its ranking "
                "is not proven yet.")
        if any(label.startswith("Trial slip") for label in labels):
            note_lines.append(
                "Trial slip still being measured, not approved "
                "permanent.")
        raw_note = str(s.get("note") or "").strip()
        if (raw_note and len(raw_note) <= 220
                and not board_presentation.presentation_violations(raw_note)
                and "trial slip" not in raw_note.lower()
                and "slip score" not in raw_note.lower()):
            note_lines.append(raw_note)
        for _basket_alias in _basket_alias_entries[:3]:
            _basket_note = _report51_bounded_text(
                _basket_alias.get("alias_disclosure"), "", 300)
            if code and _basket_note:
                note_lines.append(_basket_note)
        if _basket_omitted or len(_basket_alias_entries) > 3:
            note_lines.append(
                "%d further basket alias disclosure%s omitted "
                "from this card bound."
                % (_basket_omitted
                   + max(0, len(_basket_alias_entries) - 3),
                   "s were" if _basket_omitted
                   + max(0, len(_basket_alias_entries) - 3) != 1
                   else " was"))
        if _booked_invalid and code:
            note_lines.append(
                "%d recorded code%s not a valid booking code "
                "shape and not linked."
                % (_booked_invalid,
                   "s are" if _booked_invalid != 1 else " is"))
        if _alias_invalid and code and not _is_alias:
            note_lines.append(
                "%d recorded alias code%s not a valid booking "
                "code shape and not linked."
                % (_alias_invalid,
                   "s are" if _alias_invalid != 1 else " is"))
        _canonical_entry = {} if _blocked else (
            booked_by_category.get(s.get("category")) or {})
        _alias_categories = _canonical_entry.get("alias_categories")
        _alias_shown = 0
        for _alias_category in (
                _alias_categories[:51]
                if type(_alias_categories) in (list, tuple)
                else []):
            if type(_alias_category) is not str:
                continue
            if _alias_shown >= 10:
                note_lines.append(
                    "Further alias disclosures omitted from "
                    "this card bound.")
                break
            _alias_row = _report51_resolve_category(_alias_category)
            if _alias_row is not None and _alias_row[3] != "eligible":
                continue
            _alias_key = _alias_row[0] if _alias_row \
                else _alias_category.strip()
            _alias = booked_by_category.get(_alias_key) or {}
            _alias_name = (
                _report51_bounded_text(
                    _alias.get("display_name"), "")
                or _report51_bounded_text(
                    display.get(_alias_key), "")
                or (_alias_row[1] if _alias_row
                    else _report51_bounded_text(
                        _alias_key, "Alias category")))
            _alias_code_text = code or live_code(
                _canonical_entry.get("code"))
            if _alias_code_text:
                _alias_shown += 1
                note_lines.append(
                    "Alias disclosure: %s has the identical leg "
                    "set and same code %s. It is not a separate "
                    "category claim."
                    % (_alias_name, _alias_code_text))
        note = "".join(
            "<br><span class='meta'>%s</span>" % esc(line)
            for line in note_lines)
        # Joint chance stays visible in plain words. A slip row
        # with no recorded joint estimate gets it recomputed live
        # from its legs. Nothing is invented when it cannot be
        # computed.
        joint = s.get("joint_honesty")
        if (not isinstance(joint, dict)
                or joint.get("naive_joint") is None) \
                and s.get("legs") and _p2 is not None:
            try:
                joint = _p2.joint_honesty(
                    s.get("name") or s.get("category"),
                    s["legs"],
                    combined_odds=s.get("combined_odds")) or joint
            except Exception:
                pass
        joint_text = ""
        if isinstance(joint, dict) \
                and joint.get("naive_joint") is not None:
            joint_text = (
                "Chance all legs win together: simple estimate %s. "
                "Adjusted estimate %s after allowing for legs moving "
                "together and for confidence being too high. "
                "Cautious lower estimate %s.%s" % (
                    _joint_pct(joint.get("naive_joint")),
                    _joint_pct(
                        joint.get("dependence_adjusted_joint")),
                    _joint_pct(
                        joint.get("conservative_lower_bound_joint")),
                    " The adjustment is interim and has not been "
                    "fitted from settled results yet."
                    if joint.get("rho_source") == "interim_unfitted"
                    else ""))
        elif isinstance(joint, dict) \
                and joint.get("status") == "unavailable":
            joint_text = (
                "Chance all legs win together is not available for "
                "this slip. No joint estimate has been invented.")
        leg_list = ""
        if s["leg_summaries"]:
            # B2: a family slip leg that differs from the board pick
            # prints the board pick beside it on the slip card itself,
            # not only on the fixture card.
            items = ""
            for leg, summary in zip(s.get("legs") or [],
                                    s["leg_summaries"]):
                _event_id = leg.get("eventId") \
                    if isinstance(leg, dict) else None
                v = byid.get(_event_id) \
                    if type(_event_id) in (str, int) else None
                suffix = ""
                if v and v.get("verdict") == "SELECTION" and (
                        leg.get("market"), leg.get("outcome"),
                        leg.get("specifier")) != (
                        v.get("market"), v.get("outcome"),
                        v.get("specifier")):
                    suffix = " " + _report51_bounded_text(
                        " Board pick: %s %s%s @ %s, different "
                        "from this slip leg." % (
                            _report51_bounded_text(
                                _safe_market_name(v), "", 80),
                            _report51_bounded_text(
                                v.get("outcome"), "", 80),
                            " (%s)" % _report51_bounded_text(
                                v.get("specifier"), "", 40)
                            if v.get("specifier") else "",
                            fmt_odds(v.get("odds"))), "", 240)
                # Best 40 legs print engine origin; agreement
                # legs print both chances, gap and stamped
                # flag, Peter 28 Dec 2026. Recorded values are
                # bounded before printing.
                _origin = (leg or {}).get("engine_origin") \
                    if isinstance(leg, dict) else None
                if _origin:
                    suffix += " Engine: %s." % _report51_bounded_text(
                        _origin, "", 40)
                    if _origin == "agreement":
                        suffix += (
                            " GOAT chance %s, Oracle chance %s, "
                            "gap %s, stamped %s." % (
                                _report51_chance_text(
                                    leg.get("goat_probability")),
                                _report51_chance_text(
                                    leg.get("oracle_probability")),
                                _report51_chance_text(
                                    leg.get("agreement_gap")),
                                "yes" if leg.get(
                                    "agreement_stamped") else "no"))
                items += f"<li>{esc(summary + suffix)}</li>"
            if len(s["leg_summaries"]) > len(s.get("legs") or []):
                items += "".join(
                    f"<li>{esc(x)}</li>"
                    for x in s["leg_summaries"][len(s.get("legs") or []):])
            _entry = {} if _blocked else (
                booked_by_category.get(s.get("category")) or {})
            _booked_n = _entry.get("booked_legs")
            if not isinstance(_booked_n, int) \
                    or isinstance(_booked_n, bool):
                _booked_n = _entry.get("legs")
            if not isinstance(_booked_n, int) \
                    or isinstance(_booked_n, bool) \
                    or not 0 <= _booked_n <= 10000:
                _booked_n = None
            _legs_label = ("Legs (%d intended, %d booked)"
                           % (len(s["legs"]), _booked_n)
                           if isinstance(_booked_n, int)
                           and _booked_n != len(s["legs"])
                           else "Legs (%d)" % len(s["legs"]))
            leg_list = (f"<details><summary>{_legs_label}</summary>"
                        f"<ol>{items}</ol></details>")
        # F-351: heading is the BOOKED (achieved-odds) name when
        # booking renamed the slip -- never the target name over a
        # sub-band slip ("1000 odds" over 462.66 booked).
        booked_entry = {} if _blocked else (
            booked_by_category.get(s.get("category")) or {})
        booked_legs = booked_entry.get("booked_legs")
        if not isinstance(booked_legs, int) \
                or isinstance(booked_legs, bool):
            booked_legs = booked_entry.get("legs")
        if not isinstance(booked_legs, int) \
                or isinstance(booked_legs, bool) \
                or not 0 <= booked_legs <= 10000:
            booked_legs = len(s["legs"])
        booked_odds = None
        for _odds_value in (booked_entry.get("achieved_odds"),
                            booked_entry.get("combined_odds"),
                            booked_entry.get("recorded_total_odds"),
                            s.get("combined_odds")):
            _odds_number = _finite_number(_odds_value)
            if _odds_number is not None \
                    and 0 < _odds_number <= _REPORT51_MAX_ODDS:
                booked_odds = _odds_number
                break
        heading = _report51_bounded_text(
            board_presentation.plain_slip_heading(
                board_presentation.slip_display_name(
                    s.get("category"),
                    _report51_bounded_text(
                        booked_entry.get("display_name"), "")
                    or _report51_bounded_text(
                        booked_names.get(s.get("category")), "")
                    or s["name"]),
                legs=booked_legs, odds=booked_odds),
            s["name"], 200)
        if heading.startswith("Short today:"):
            note += ("<br><span class='meta'>%s</span>" % esc(
                _report51_bounded_text(
                    board_presentation.plain_shortfall_line(
                        _report51_bounded_text(
                            booked_entry.get("shortfall"), "short",
                            120)), "", 200)))
        # Exactly one copy control per code in the whole
        # table (lane 5956). The load link above renders on
        # every booked card, alias disclosure included. The
        # copy control renders once, on the canonical claim
        # card when that card is in this table, otherwise on
        # the first card that carries the code.
        _alias_copy_parts = set()
        if _is_alias:
            _alias_copy_parts = {
                part.upper()
                for part in booking_links.split_codes(code)}
        for _basket_alias in _basket_alias_entries:
            _valid, _invalid = alias_code(
                _basket_alias.get("code")
                if isinstance(_basket_alias.get("code"), str)
                else "")
            _alias_copy_parts.update(
                part.upper()
                for part in booking_links.split_codes(_valid))
        if s.get("category") == "singles_basket" and not _is_alias:
            # A numbered basket code is this card's own claim,
            # even when a basket alias entry repeats it. The
            # rendered set still keeps the table at one copy
            # control for that code.
            for _value in booking_links.numbered_basket_values(
                    codes):
                _valid, _invalid = alias_code(
                    _value if isinstance(_value, str) else "")
                _alias_copy_parts.difference_update(
                    part.upper()
                    for part in booking_links.split_codes(_valid))
        copy_buttons = ""
        for part in booking_links.split_codes(code):
            _upper = part.upper()
            if _upper in _copy_rendered:
                continue
            if (_upper in _alias_copy_parts
                    and _upper in _canonical_copy_codes):
                continue
            _copy_rendered.add(_upper)
            copy_buttons += (
                "<button class='copy' type='button' "
                "data-copy='%s'>Copy code</button>" % esc(part))
        code_panel = (
            "<div class='code'><div>%s</div><div>%s</div></div>"
            % (code_cell, copy_buttons)) if code else (
            "<div class='empty'>%s</div>" % code_cell)
        status = ("Print only" if _never_book == "print_only" else
                  "Benchmark" if _never_book == "benchmark" else
                  "Alias" if (_is_alias or _basket_alias_entries)
                  and not (s.get("category") == "singles_basket"
                           and code and not _is_alias)
                  else "Booked" if code else
                  "Empty" if not s["legs"] else "Code pending")
        code_parts = booking_links.split_codes(code)
        metric_count = len(code_parts) if (
            s.get("category") == "singles_basket" and code_parts) else booked_legs
        metric_label = ("Separate codes" if (
            s.get("category") == "singles_basket" and code_parts) else "Legs")
        if s.get("category") == "singles_basket" and code_parts and len(code_parts) != len(s["legs"]):
            note += ("<br><span class='meta'>%d separate codes are "
                     "listed. The slip record held %d intended "
                     "singles, so the count above matches the codes "
                     "you can load.</span>" % (len(code_parts), len(s["legs"])))
        card = (
            f"<article class='slip reveal' style='--i:{(i - 1) % 9}'>"
            f"<div class='slip-top'><h3>{esc(heading)}</h3>"
            f"<span class='badge {'sky' if code else 'warn'}'>"
            f"{status}</span></div>"
            + ("" if status == "Empty" else
               f"<div class='metrics'>"
               f"<div class='metric'><b>{metric_count}</b>"
               f"<span>{metric_label}</span></div>")
            + (f"<div class='metric'><b>1</b>"
               f"<span>Leg in each code</span></div>"
               f"<div class='metric'><b>{len(code_parts)}</b>"
               f"<span>Codes listed</span></div></div>"
               if s.get("category") == "singles_basket" and code_parts else
               "" if status == "Empty" else
               f"<div class='metric'><b>{fmt_combined(booked_odds)}</b>"
               f"<span>Combined odds</span></div>"
               f"<div class='metric'><b>{hit}</b>"
               f"<span>Estimated hit rate</span></div></div>")
            + f"{code_panel}"
            + (f"<p class='meta'>{esc(joint_text)}</p>"
               if joint_text else "")
            + (f"<details><summary>Slip checks</summary>"
               f"<div class='meta'>{note}</div></details>" if note else "")
            + leg_list + "</article>")
        rows.append((
            board_presentation.slip_order_key(
                s.get("category"), heading, has_code=bool(code),
                is_empty=not code and not s["legs"]),
            status, card))
    head = ("<p><b>Booked slips come first.</b> Each code has a "
            "SportyBet load link beside it. No stake is placed by "
            "this report. Slips with no code are grouped after the "
            "booked slips, with one plain reason each. Booking "
            "re-reads live odds for the chosen market. A leg is "
            "dropped only if its market is no longer offered or "
            "its kickoff is inside 30 minutes.</p>")
    if omitted_cards:
        head += ("<p class='note'>%d recorded slip row%s omitted "
                 "from this report surface bound.</p>"
                 % (omitted_cards,
                    "s were" if omitted_cards != 1 else " was"))
    if codes_excess:
        head += ("<p class='note'>%d recorded code entr%s past "
                 "the 512 scan bound omitted from code lookup. "
                 "No code was invented for the omitted "
                 "entries.</p>"
                 % (codes_excess,
                    "ies were" if codes_excess != 1 else "y was"))
    if entries_excess:
        head += ("<p class='note'>%d recorded booked entr%s "
                 "past the 512 scan bound omitted from this "
                 "report. No code was invented for the omitted "
                 "entries.</p>"
                 % (entries_excess,
                    "ies were" if entries_excess != 1
                    else "y was"))
    if codes_missing:
        head += ("<p class='note'>Booking codes are being generated now and will be added to this "
                 "table once booking completes. No code is shown here yet — none has been invented.</p>")
    rows.sort(key=lambda item: item[0])
    groups = []
    for title, statuses in (
            ("Booked slips", ("Booked",)),
            ("Alias disclosures", ("Alias",)),
            ("Code pending", ("Code pending",)),
            ("Print only and benchmark",
             ("Print only", "Benchmark")),
            ("No code today", ("Empty",))):
        cards = [card for _key, status, card in rows if status in statuses]
        if cards:
            groups.append(
                "<h3>%s (%d)</h3><div class='slips'>%s</div>"
                % (title, len(cards), "".join(cards)))
    return head + "".join(groups)


# ------------------------------------------------- report honesty (A3 etc)
# 18 Dec 2026 audit A3/A4/C1/C2/D4/D5: headlines, coverage, Notes and
# pick cards must all read from the same pools and the same manifest.
# Headlines come from the slip-eligible, non-thin, not-NOT_SUPPORTED
# pool only. Value means EV (points per 100 staked), not edge.

def _num_or_none(x):
    return float(x) if isinstance(x, (int, float)) \
        and not isinstance(x, bool) else None


def _audit_bound(audit, v):
    """Exact-key binding, one truth in board_presentation."""
    return board_presentation._audit_bound(audit, v)


def _accepted_audit(v):
    """(audit, accepted label, stale) for the shipped selection.

    One label truth: board_presentation.audit_state. The audit
    bound to the exact final market, line, outcome and odds
    judges it; a stamped audit that mismatches the shipped
    pick reads UNVERIFIABLE (watchlist) and NOT_SUPPORTED
    is kept (hard
    block). Header, cards, headline pool and slip pool read
    the same label."""
    state = board_presentation.audit_state(v)
    return state["audit"], state["label"], state["stale"]


def _audit_verdict(v):
    return board_presentation.accepted_audit_label(v)


def reaudit_stale_verdicts(verdicts, enrichment):
    """Fresh exact audit for stale rows, before slips build.

    An odds refresh after verification (Arsenal v Man Utd
    corners audited at 1.45, shipped at 1.46) left the audit
    stale, so the card read watchlist and the header counted
    zero slip-eligible while the verdict stamp said eligible.
    The cure is a fresh audit on the final market, line,
    outcome and odds with the fixture enrichment record, not
    a relaxed binding: Q4 stays, NOT_SUPPORTED hard-blocks
    every slip and UNVERIFIABLE is watchlist only. A re-audit
    that fails leaves the row stale and downgraded, named on
    the card, never silently supported. Picks never change;
    the arbiter still only chooses GOAT, Oracle or reject.
    Returns (verdicts, stats)."""
    import repair_evidence

    def _reaudit(verdict, record):
        if not isinstance(record, dict) or not record:
            # No enrichment record: a fresh audit would judge
            # an empty packet, not the fixture. Stay stale and
            # downgraded (watchlist) instead of inventing a
            # NOT_SUPPORTED from missing inputs.
            raise ValueError("no enrichment record for re-audit")
        return repair_evidence._default_reaudit(verdict, record)

    repaired, stats = repair_evidence.repair_verdicts(
        {"verdicts": verdicts},
        reaudit_fn=_reaudit,
        enrichment=enrichment if isinstance(enrichment, dict)
        else {})
    return repaired.get("verdicts") or verdicts, stats


def persist_repaired_verdicts(verdicts_data, verdicts, stats,
                              base=None):
    """Write re-audit repairs back to verdicts.json, atomically.

    22 Dec 2026: the repair ran in memory only, so slips read the
    fresh audit while the self check and validator still read the
    audit stub on disk. The gate then fallthrough-changed forty
    six picks and validation failed on incoherent fields. One
    label truth means the repaired board is the board on disk.
    An unchanged board is never rewritten, so fingerprints and
    gated renders stay byte stable.
    """
    changed = any((stats or {}).get(key) for key in (
        "reaudited", "downgraded", "stale", "no_audit",
        "reaudit_failed"))
    if not changed:
        return False
    doc = dict(verdicts_data or {})
    doc["verdicts"] = verdicts
    path = os.path.join(base or BASE, "verdicts.json")
    tmp = "%s.tmp.%d" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    os.replace(tmp, path)
    return True


def verifier_headline(result, swap_records=None,
                      correction_records=None, label_records=None):
    """One headline with proposed, shipped, reverted and labels.

    Proposed swaps that were reverted never shipped, so they
    cannot name the verdict: PASS_WITH_SWAPS with shipped 0
    reads PASS_LABELLED (or PASS when nothing was labelled).
    Counts come from verifier_counts, then summary, then the
    swap log records, in that order."""
    result = result if isinstance(result, dict) else {}
    counts = result.get("verifier_counts") or {}
    summary = result.get("summary") or {}
    proposed = counts.get("swaps_proposed",
                          summary.get("swaps_proposed",
                                      summary.get("swaps",
                                                  swap_records)))
    reverted = counts.get(
        "swaps_reverted",
        summary.get("swaps_reverted",
                    len(result.get("reverted_swaps") or [])))
    shipped = counts.get("swaps_shipped",
                         summary.get("swaps_shipped"))
    if shipped is None and proposed is not None:
        shipped = max(0, proposed - (reverted or 0))
    corrections = counts.get("corrections",
                             summary.get("corrections",
                                         correction_records))
    labels = counts.get("labels",
                        summary.get("labels", label_records))
    word = str(result.get("verdict") or "?")
    if word == "PASS_WITH_SWAPS" and not shipped \
            and not corrections:
        word = "PASS_LABELLED" if labels else "PASS"
    return ("Verifier: %s, swaps proposed %s, shipped %s, "
            "reverted %s, corrections %s, labels %s, "
            "%d legs re-derived."
            % (word, proposed, shipped, reverted, corrections,
               labels, len(result.get("legs") or [])))


def _data_score(v):
    for key in ("data_score_published", "story_data_100", "data_score"):
        n = _num_or_none(v.get(key))
        if n is not None:
            return n
    bd = v.get("score_breakdown")
    return _num_or_none(bd.get("data")) if isinstance(bd, dict) else None


def _is_thin(v):
    if v.get("thin_data") or v.get("verdict_thin_data") \
            or v.get("story_thin_data"):
        return True
    score = _data_score(v)
    return score is not None and score < 40


def _ev_pts(v):
    """The one headline EV everywhere: recomputed from the GOAT
    probability and printed odds. Stamped ev_value on another
    basis never drives dashboard counts, Best value or rows."""
    return board_presentation.headline_ev(v)


def _lb_ev_pts(v):
    """Lower-bound EV in points per 100 staked (lb_ev is a fraction:
    lb_chance x odds - 1). The pessimistic twin of EV."""
    lb = _num_or_none(v.get("lb_ev"))
    return lb * 100.0 if lb is not None else None


def _xg_missing(v):
    kind = str(v.get("xg_kind") or "none").strip().lower()
    source = str(v.get("xg_source") or "").strip().lower()
    return kind not in ("real", "measured", "proxy", "proxy_shots",
                        "shots-proxy", "mirrored", "copied") \
        or source == "apwin"


def headline_pool(verdicts, now=None):
    """Selections fit to headline: positive gate proof only
    (board_presentation.headline_pass, a stricter subset of the
    slip-eligible clean pool that labels cards). A pick without
    positive proof never headlines Strongest, Best value or
    Top 10, even when it is slip-eligible by clean-pool rank."""
    return [v for v in verdicts or []
            if isinstance(v, dict)
            and board_presentation.headline_pass(v, now)]


def headline_picks(verdicts, now=None):
    sels = [v for v in verdicts or []
            if isinstance(v, dict) and v.get("verdict") == "SELECTION"]
    pool = headline_pool(sels, now)
    by_conf = sorted(pool, key=lambda v: (
        -(_num_or_none(v.get("confidence")) or 0),
        -(_num_or_none(v.get("combined_score")) or 0),
        str(v.get("kickoff_wat") or "")))
    by_edge = sorted(pool, key=lambda v: (
        -(_num_or_none(v.get("value_edge")) or 0),
        -(_ev_pts(v) or 0)))
    with_ev = [v for v in pool if _ev_pts(v) is not None]
    # Excluded reasons are mutually exclusive, in this order, so
    # they sum to every selection outside the pool exactly once.
    excluded = {"thin": 0, "not_supported": 0, "slip_ineligible": 0,
                "no_gate_proof": 0}
    pool_ids = {id(v) for v in pool}
    for v in sels:
        if id(v) in pool_ids:
            continue
        if _is_thin(v):
            excluded["thin"] += 1
        elif _audit_verdict(v) == "NOT_SUPPORTED":
            excluded["not_supported"] += 1
        elif v.get("slip_eligible") is False:
            excluded["slip_ineligible"] += 1
        else:
            excluded["no_gate_proof"] += 1
    return {
        "pool": pool,
        "strongest": by_conf[:5],
        "top10": by_edge[:10],
        "best_value": max(with_ev, key=_ev_pts) if with_ev else None,
        "excluded": excluded,
    }


def _pick_row(i, v):
    ev, lb = _ev_pts(v), _lb_ev_pts(v)
    return (f"<tr><td>{i}. {esc(v.get('home'))} v {esc(v.get('away'))}</td>"
            f"<td>{esc(_display_market_name(v.get('market'), v.get('specifier')))} {esc(v.get('outcome'))}</td>"
            f"<td class='num'>{fmt_odds(v.get('odds'))}</td>"
            f"<td class='num'>{v.get('confidence')}%</td>"
            f"<td class='num'>{fmt_edge(v.get('value_edge'))}</td>"
            f"<td class='num'>{fmt_edge(ev)}</td>"
            f"<td class='num'>{fmt_edge(lb)}</td></tr>")


def dashboard_honesty_html(verdicts, now=None):
    """Plain strongest and value summary for the main reading path.

    The detailed exclusion audit stays in Checks. Here the reader
    sees only how many picks passed every headline check, the
    strongest picks that actually qualify, and the best value pick.
    Headings always carry the true count.
    """
    sels = [v for v in verdicts or []
            if isinstance(v, dict) and v.get("verdict") == "SELECTION"]
    h = headline_picks(sels, now)
    ev_pos = sum(1 for v in sels if (_ev_pts(v) or 0) > 0)
    parts = [
        "<p><b>Picks priced better than fair value: %d of %d.</b> "
        "Fair value means the price that matches the estimated "
        "chance. A better price can still lose. It only means the "
        "price pays more than the estimated chance requires.</p>"
        % (ev_pos, len(sels)),
        "<p class='meta'>Only %d of %d selections passed every "
        "headline check. The rest stay in the fixture cards with "
        "their reason. Thin data picks are not used in slips.</p>"
        % (len(h["pool"]), len(sels)),
    ]
    bv = h["best_value"]
    if bv is not None:
        parts.append(
            "<p><b>Best value pick:</b> %s v %s, %s %s at %s odds, "
            "estimated chance %s%%. Value margin %s points per 100 "
            "staked. Cautious value margin %s.</p>"
            % (esc(bv.get("home")), esc(bv.get("away")),
               esc(_display_market_name(bv.get("market"), bv.get("specifier"))), esc(bv.get("outcome")),
               fmt_odds(bv.get("odds")), esc(bv.get("confidence")),
               fmt_edge(_ev_pts(bv)), fmt_edge(_lb_ev_pts(bv))))
    else:
        parts.append("<p><b>Best value pick:</b> none qualified.</p>")
    head = ("<table><tr><th>Fixture</th><th>Pick</th><th>Odds</th>"
            "<th>Estimated chance</th><th>Price margin</th>"
            "<th>Value margin</th><th>Cautious value margin</th></tr>")
    strongest = h["strongest"]
    parts.append("<h3>%s</h3>" % esc(
        board_presentation.strongest_heading(len(strongest))))
    if strongest:
        combined = math.prod(float(v["odds"]) for v in strongest
                             if _num_or_none(v.get("odds")))
        hit = math.prod(float(v["confidence"]) / 100 for v in strongest
                        if _num_or_none(v.get("confidence")) is not None)
        parts.append(
            "<p class='meta'>Ranked by estimated chance. Together "
            "they make %s odds, with an estimated chance of %s that "
            "all of them win.</p>" % (fmt_combined(combined),
                                      fmt_hitrate(hit)))
        parts.append(head + "".join(
            _pick_row(i, v) for i, v in enumerate(strongest, 1))
            + "</table>")
    else:
        parts.append("<p>No pick passed every headline check.</p>")
    if h["top10"]:
        parts.append(
            "<h3>Best value picks (%d)</h3>" % len(h["top10"])
            + "<p class='meta'>Ranked by price margin. The value "
              "margin sits beside it, so a short price cannot hide "
              "poor value.</p>"
            + head + "".join(
                _pick_row(i, v) for i, v in enumerate(h["top10"], 1))
            + "</table>")
    return "\n".join(parts)


def future_selections_index_html(verdicts, now, anchor_by_id=None):
    """Future selections first, as an index into the cards.

    A late board can carry hundreds of started fixtures. The
    selections a reader can still act on are listed first, in
    kickoff order, each linking to its fixture card. Started
    selections never enter the index.
    """
    rows = board_presentation.future_selection_index(
        verdicts, now, anchor_by_id=anchor_by_id)
    parts = ["<h2 id='future-selections'>Future selections "
             "index (%d)</h2>" % len(rows),
             "<p class='sub'>Selections kicking off outside the "
             "30 minute booking buffer, earliest first. Started "
             "fixtures are listed after the future ones.</p>"]
    if not rows:
        parts.append("<p>No future selections on this board.</p>")
        return "\n".join(parts)
    parts.append("<table><tr><th>Kickoff, Nigerian time</th><th>Fixture</th>"
                 "<th>Selection</th><th>Odds</th>"
                 "<th>Confidence</th></tr>")
    for row in rows:
        label = "%s v %s" % (row.get("home"), row.get("away"))
        if row.get("anchor"):
            label = "<a href='#%s'>%s</a>" % (
                esc(row["anchor"]), esc(label))
        else:
            label = esc(label)
        selection = "%s %s%s" % (
            row.get("market") or "", row.get("outcome") or "",
            (" (%s)" % row["specifier"])
            if row.get("specifier") else "")
        parts.append(
            "<tr><td>%s</td><td>%s<br><span class='meta'>%s "
            "%s</span></td><td>%s</td><td>%s</td><td>%s</td></tr>"
            % (esc(kickoff_short(
                {"kickoff_wat": row.get("kickoff_wat") or ""})), label,
               esc(row.get("league")), "",
               esc(selection.strip()), esc(fmt_odds(row.get("odds"))),
               esc(row.get("confidence"))))
    parts.append("</table>")
    return "\n".join(parts)


def count_reconciliation_html(listed, verdicts, excluded=None):
    """Listed = reported + excluded, on the board itself.

    Every excluded fixture is named with its reason. A count
    that does not reconcile prints its problems here and
    FAILs the checklist acq-count item.
    """
    parts = ["<h2 id='count-reconciliation'>Fixture count "
             "reconciliation</h2>"]
    if listed is None:
        parts.append(
            "<p><b>Listed fixtures not recorded</b> (no "
            "fixtures.json beside this report), so listed = "
            "reported + excluded cannot be checked here. The "
            "checklist records the same gap.</p>")
        return "\n".join(parts)
    record = board_presentation.reconcile_fixture_counts(
        listed, verdicts, excluded)
    counts = record["counts"]
    by_reason = ", ".join(
        "%s: %d" % kv for kv in
        sorted(record["excluded_by_reason"].items())) or "none"
    parts.append(
        "<p>Listed <b>%d</b> %s reported <b>%d</b> + excluded "
        "<b>%d</b> (%s).</p>"
        % (counts["listed"], "=" if record["ok"] else "!=",
           counts["reported"],
           counts["excluded"], esc(by_reason)))
    if record["excluded"]:
        parts.append("<p><b>Excluded fixtures, named:</b></p><ul>")
        for rec in record["excluded"]:
            parts.append(
                "<li>%s v %s (%s, %s, kickoff %s, source %s, "
                "markets %s, bindable %s) [%s] %s</li>"
                % (esc(rec.get("home")), esc(rec.get("away")),
                   esc(rec.get("league")), esc(rec.get("eventId")),
                   esc(rec.get("kickoff_wat")),
                   esc(rec.get("event_source") or "not recorded"),
                   esc(rec.get("market_count")),
                   esc(rec.get("bindable_markets")),
                   esc(rec.get("reason_code")),
                   esc(rec.get("reason"))))
        parts.append("</ul>")
    if record["problems"]:
        parts.append("<p><b>Count reconciliation FAILED:</b></p><ul>")
        for problem in record["problems"]:
            parts.append("<li>%s</li>" % esc(problem))
        parts.append("</ul>")
    return "\n".join(parts)


def coverage_manifest(coverage, census, verdicts):
    """One coverage manifest for dashboard, fixture header and Notes.
    Every share carries its denominator."""
    cov = coverage or {}
    fixtures = cov.get("events_after_filters") or len(verdicts or [])
    m = {"fixtures": fixtures,
         "leagues_total": cov.get("leagues_total"),
         "per_source_failures": cov.get("per_source_failures") or {}}
    for key in ("odds_present_share", "stats_present_share", "xg_share",
                "weather_share", "elo_share"):
        m[key] = _num_or_none(cov.get(key))
    if isinstance(census, dict) and census.get("markets_offered"):
        m["markets_scored"] = census.get("markets_scored")
        m["markets_offered"] = census.get("markets_offered")
        m["scored_share"] = _num_or_none(census.get("scored_share"))
        if m["scored_share"] is None and m["markets_scored"] is not None:
            m["scored_share"] = m["markets_scored"] / m["markets_offered"]
        m["scored_floor"] = _num_or_none(census.get("floor"))
    return m


def _share_text(share, fixtures):
    if share is None:
        return "not recorded"
    return f"{share * 100:.1f}% of {fixtures} fixtures"


def coverage_manifest_text(m):
    parts = []
    if m.get("markets_offered"):
        floor = m.get("scored_floor")
        parts.append(
            f"Markets checked {m['markets_scored']:,} of "
            f"{m['markets_offered']:,} markets offered "
            f"(checked share = "
            f"{m['scored_share'] * 100:.1f}%"
            + (f", target {floor * 100:.0f}%" if floor else "")
            + ")")
    else:
        parts.append("Markets checked: count unavailable, share not "
                     "printed rather than guessed")
    parts.append("odds + market inventory "
                 + _share_text(m.get("odds_present_share"),
                               m["fixtures"]))
    parts.append("stats " + _share_text(m.get("stats_present_share"),
                                        m["fixtures"]))
    parts.append("expected goals data " + _share_text(m.get("xg_share"), m["fixtures"]))
    parts.append("weather " + _share_text(m.get("weather_share"),
                                          m["fixtures"]))
    parts.append("team strength ratings " + _share_text(m.get("elo_share"), m["fixtures"]))
    if m.get("leagues_total"):
        parts.append(f"{m['leagues_total']} leagues")
    fails = m.get("per_source_failures") or {}
    parts.append("source failures " + (", ".join(
        f"{k}: {n}" for k, n in sorted(fails.items()))
        if isinstance(fails, dict) and fails else "none recorded"))
    return "; ".join(parts) + "."


def notes_html(manifest, verdicts, notes=None):
    """Notes generated from the same manifest as the dashboard, with
    the formulas the numbers actually use."""
    sels = [v for v in verdicts or []
            if isinstance(v, dict) and v.get("verdict") == "SELECTION"]
    no_bets = [v for v in verdicts or []
               if isinstance(v, dict) and v.get("verdict") != "SELECTION"]
    reasons = Counter(str(v.get("no_bet_reason_code") or "unrecorded")
                      for v in no_bets)
    below = sum(1 for v in sels
                if _num_or_none(v.get("confidence")) is not None
                and _num_or_none(v.get("implied_prob")) is not None
                and v["confidence"] < v["implied_prob"])
    goals_only = sum(1 for v in sels if _xg_missing(v))
    lb = [_lb_ev_pts(v) for v in sels if _lb_ev_pts(v) is not None]
    lb_neg = sum(1 for x in lb if x < 0)
    lb_agree = sum(1 for v in sels if v.get("lb_agrees_with_pick"))
    parts = [
        f"<p><b>Coverage (one manifest, same numbers as the "
        f"dashboard).</b> {esc(coverage_manifest_text(manifest))}</p>",
        f"<p><b>xG basis.</b> goals-only on {goals_only} of "
        f"{len(sels)} selections (no engine xG input; each such pick "
        f"card carries a goals-only badge). A goals-only probability "
        f"is built from goals and form, not expected goals, so read "
        f"its edge with that limit.</p>",
        "<p><b>Method, formulas as printed.</b> Value edge (points) "
        "= confidence minus the de-vigged fair implied probability "
        "printed on the card (the bookmaker margin removed; it is "
        "not 100 / odds). EV (points per 100 staked) = win% x "
        "(odds - 1) - lose%, with any push refunded; EV is the "
        "number that decides profit at the printed price, so a "
        "positive edge can still carry a negative EV once the "
        "margin is paid. Lower-bound EV is the same EV recomputed "
        "at a pessimistic lower-bound chance (lb_chance x odds - 1, "
        "in points per 100 staked) and is printed beside EV on "
        "every pick card: it answers how bad the pick looks if the "
        "true chance sits at the low end of its range. The shipped "
        "pick is ranked on the headline chance and story fit, not "
        "on lower-bound EV, which is why the two can disagree"
        + (f" (lower-bound EV negative on {lb_neg} of {len(lb)} "
           f"selections; the lower-bound-best market matches the "
           f"shipped pick on {lb_agree} selections)" if lb else "")
        + ".</p>",
        f"<p><b>No-bet rule, as shipped.</b> Confidence below the "
        f"de-vigged fair implied probability is not by itself a "
        f"no-bet rule on this board: {below} of {len(sels)} shipped "
        f"selections sit below it and are labelled by their edge "
        f"and EV. No bet rows carry their recorded reason "
        f"({esc(', '.join(f'{k}: {n}' for k, n in sorted(reasons.items())) or 'none')}); "
        f"a fixture with no priceable market, no usable data, a "
        f"kicked-off start or a thin non-senior profile gets no "
        f"bet. Simulated (SRL) fixtures are excluded from the "
        f"sweep. Anything not acquired is marked Not publicly "
        f"available; nothing was invented to fill a gap.</p>",
    ]
    if notes:
        parts.append("<p><b>Analysis notes.</b> "
                     + " ".join(esc(n) for n in notes) + "</p>")
    return "\n".join(parts)


def slip_membership(slips):
    """eventId -> [{slip, market, outcome, specifier, odds}] from the
    slips as built/booked, so a card can name its slips and show any
    slip leg that differs from the board pick."""
    out = {}
    for slip in slips or []:
        if not isinstance(slip, dict):
            continue
        for leg in slip.get("legs") or []:
            if isinstance(leg, dict) and leg.get("eventId"):
                out.setdefault(leg["eventId"], []).append({
                    "slip": slip.get("name") or slip.get("category"),
                    "market": leg.get("market"),
                    "outcome": leg.get("outcome"),
                    "specifier": leg.get("specifier"),
                    "odds": leg.get("odds")})
    return out


def _membership_html(v, membership):
    legs = (membership or {}).get(v.get("eventId")) or []
    if v.get("verdict") != "SELECTION":
        return ""
    if not legs:
        return ("<p class='meta'>In slips: none. This pick is on no "
                "slip on this board.</p>")
    names = ", ".join(str(l["slip"]) for l in legs)
    parts = [f"<p class='meta'>In slips: {esc(names)}.</p>"]
    for leg in legs:
        if (leg.get("market"), leg.get("outcome"),
                leg.get("specifier")) != (v.get("market"),
                                          v.get("outcome"),
                                          v.get("specifier")):
            parts.append(
                f"<p class='meta'>Board pick: {esc(_display_market_name(v.get('market'), v.get('specifier')))} "
                f"{esc(v.get('outcome'))}"
                + (f" ({esc(v.get('specifier'))})"
                   if v.get("specifier") else "")
                + f" @ {fmt_odds(v.get('odds'))}. Slip leg in "
                f"{esc(leg['slip'])}: {esc(_display_market_name(leg.get('market'), leg.get('specifier')))} "
                f"{esc(leg.get('outcome'))}"
                + (f" ({esc(leg.get('specifier'))})"
                   if leg.get("specifier") else "")
                + f" @ {fmt_odds(leg.get('odds'))}, different from "
                f"the board pick.</p>")
    return "".join(parts)


def _parse_ts(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def odds_age_line(verdicts, events=None, now=None):
    """Q5 truthful odds-age header: median, p90, max, share over 4h,
    from per-fixture retrieval stamps. Event stamps fill fixtures
    whose verdict carries none."""
    now = now or datetime.now(timezone.utc)
    if True:
        rows = []
        ev_stamps = {}
        for e in events or []:
            if isinstance(e, dict):
                ev_stamps[e.get("eventId")] = (
                    (e.get("odds") or {}).get("retrieved_at"))
        for v in verdicts or []:
            if isinstance(v, dict):
                row = dict(v)
                if not row.get("odds_retrieved_at"):
                    row["odds_retrieved_at"] = ev_stamps.get(
                        v.get("eventId"))
                rows.append(row)
        return board_presentation.odds_age_header(rows, now)
    return ("Odds age: retrieval time not recorded for this board, "
            "so no age is claimed. Booking re-reads live odds.")


def fixture_card(n, verdict, event, msport, story=None, enrich=None,
                 membership=None, now=None):
    v = verdict
    hour = kickoff_hour(v)
    badge = "pick" if v["verdict"] == "SELECTION" else "nobet"
    pick_label = board_presentation.pick_label(v, now)
    flags = []
    if v["eventId"] == ARNETT_ID:
        flags.append("<span class='badge flag'>Kicked off before delivery — record only, not in any slip</span>")
    if SRL_MARKER in (v.get("home") or "") or SRL_MARKER in (v.get("away") or ""):
        flags.append("<span class='badge bad'>Simulated fixture: no bet</span>")
    if v["verdict"] == "SELECTION" and _is_thin(v):
        flags.append("<span class='badge flag'>Thin data: analysis only, not for slips</span>")
    if v.get("flag_for_oddsportal"):
        flags.append("<span class='badge flag'>Price margin is unusually large</span>")
    flag_html = " ".join(flags)
    if flag_html:
        flag_html = f"<div style='margin:6px 0'>{flag_html}</div>"

    # First view stays short. The full plain number line is kept
    # in audit detail and structured board data, not repeated in
    # bold above the same fact tiles.
    final_text = board_presentation.card_headline(v, now)
    body = ""
    audit_body = ("<p class='meta'><b>Pick numbers:</b> %s</p>"
                  % esc(board_presentation.card_text(v, now)))
    if v["verdict"] != "NO_BET":
        if True:
            _diag = board_presentation.raw_edge_diagnostic(v)
            if _diag:
                audit_body += f"<p class='meta'>{esc(_diag)}</p>"
            _age = board_presentation.leg_odds_age(v, now or datetime.now(timezone.utc))
            audit_body += f"<p class='meta'>{esc(_age['text'])}.</p>"
            _cov = board_presentation.coverage_vector(
                v, now or datetime.now(timezone.utc),
                enrich=enrich, event=event)
            audit_body += f"<p class='meta'>{esc(_cov['text'])}</p>"
            _watch = board_presentation.watchlist_reason(v, now)
            if _watch:
                audit_body += (f"<p class='meta'>Watchlist reason: "
                         f"{esc(_watch)}.</p>")
            _conflict = board_presentation.story_conflict_line(v)
            if _conflict:
                audit_body += f"<p class='meta'>{esc(_conflict)}</p>"
    # D-18 (10 Dec 2026): a Both Halves pick prints its measured rate
    # with its sample sizes — the rate is the pick's evidence, counted
    # from half-time scores, never a Poisson total. When the rate is
    # missing (an old verdict without the fields), say so rather than
    # printing a guessed rate.
    if v["verdict"] == "SELECTION" and v.get("market_family") == "both_halves":
        _r = v.get("both_halves_rate")
        if _r is not None:
            body += (f"<p class='bh-rate'>Both Halves Under 1.5 — No: measured rate "
                     f"<b>{_r*100:.1f}%</b> (home {v.get('both_halves_n_home')} matches, "
                     f"away {v.get('both_halves_n_away')} matches; {esc(v.get('both_halves_source') or 'half-time scores')}) — "
                     f"the share of each team's past matches in which at least one half had 2 or more goals. "
                     f"\"No\" wins when at least one half has 2 or more goals.</p>")
        else:
            body += ("<p class='bh-rate'>Both Halves Under 1.5 — No: measured rate Not publicly available.</p>")
    if v["verdict"] == "SELECTION":
        # xG label on every pick (15 Dec 2026 audit Phase 1):
        # stamped xg_label first, p2 fallback label second, plain
        # fallback text last -- never a pick with no xG basis.
        # Stamped canonical sentence first; shared builder second.
        # No second writer sentence can drift from other surfaces.
        import xg_label as _xl
        _built = _xl.verdict_label(v)
        _stamp = v.get("xg_label")
        _xg_label = _stamp if _stamp == _built else _built
        audit_body += (f"<p class='meta'><span class='badge flag'>"
                 f"{esc(_xg_label)}</span></p>")
        audit_body += _membership_html(v, membership)
    rationale = board_presentation.scrub_rationale(
        v.get('rationale', ''))
    body += "<h4>Plain reason</h4>"
    body += ("<p class='rationale'>%s</p>" % esc(
        rationale or "No plain reason was recorded for this pick."))
    body += render_story_line(story)
    body += "<h4>Data limits</h4>"
    body += ("<p class='meta'>Missing data is named as Not "
             "publicly available. It is never invented.</p>")
    body += "<h4>Audit detail</h4>" + audit_body
    body += render_two_picks(v)
    body += render_goal_verifier(v)
    body += render_llm_check_line(v)
    body += ("<p class='meta'>Fixture record: %s</p>"
             % esc(v.get("eventId") or "Not publicly available"))

    # Raw data dropdown
    rows = raw_rows(event, v, msport, enrich=enrich)
    rhtml = ["<table><tr><th>Metric</th><th>Value</th><th>Source</th><th>Retrieved</th><th>Status</th></tr>"]
    for metric, value, source, ts, status in rows:
        st_cls = "pos" if status == "Verified" else ("neg" if status == "Conflicting" else "")
        rhtml.append(f"<tr><td>{esc(metric)}</td><td>{esc(value)}</td><td>{esc(source)}</td>"
                     f"<td>{esc(ts)}</td><td class='{st_cls}'>{esc(status)}</td></tr>")
    rhtml.append("</table>")
    raw_html = f"<details><summary>Raw data ({len(rows)} metrics)</summary>{''.join(rhtml)}</details>"

    # Market inventory dropdown
    inv = inventory_rows(event, v)
    sel_count = sum(1 for r in inv if r[3])
    ihtml = [f"<p class='meta'>{len(inv)} markets offered for this fixture. "
             f"The highlighted row is the selected market. The other markets were not chosen because "
             f"none of them fit this fixture's story as well as the selected market at the available price.</p>"
             "<table><tr><th>Market</th><th>Line</th><th>Outcomes &amp; odds</th></tr>"]
    for name, spec, oc, selected in inv:
        cls = " class='sel'" if selected else ""
        ihtml.append(f"<tr{cls}><td>{esc(name)}</td><td>{esc(spec)}</td><td class='num'>{esc(oc)}</td></tr>")
    ihtml.append("</table>")
    inv_html = (f"<details><summary>Market inventory ({len(inv)} markets"
                + (f", selected: {esc(_display_market_name(v['market'], v.get('specifier')))} {esc(v['outcome'])}" if sel_count else ", selected market not in live inventory")
                + ")</summary>" + "".join(ihtml) + "</details>")

    confidence = v.get("confidence")
    confidence_text = ("%.1f%%" % confidence
                       if isinstance(confidence, (int, float))
                       and not isinstance(confidence, bool)
                       else "Not publicly available")
    ev_value = _ev_pts(v)
    ev_text = ("Price margin %s" % fmt_edge(v.get("value_edge"))
               if v.get("value_edge") is not None
               else "Not publicly available")
    return (
        f"<article class='fixture reveal' style='--i:{(n - 1) % 9}' "
        f"id='f{n}'><div class='fixture-head'>"
        f"<span class='teams'>{n}. {esc(v['home'])} v {esc(v['away'])}</span>"
        f"<span class='badge {badge}'>{esc({'Slip-eligible': 'Can be used in slips', 'Analysis pick (watchlist)': 'Analysis only'}.get(pick_label, pick_label))}</span></div>"
        f"<div class='meta'>{esc(v['league'])} · Kickoff "
        f"{esc(kickoff_short(v))} Nigerian time</div>"
        f"{flag_html}"
        f"<div class='final'><small>Final pick</small>"
        f"<strong>{esc(final_text)}</strong></div>"
        f"<div class='facts'>"
        f"<div class='fact'><b>{esc(confidence_text)}</b>"
        f"<span>Estimated chance</span></div>"
        f"<div class='fact'><b>{esc(fmt_odds(v.get('odds')))}</b>"
        f"<span>Odds</span></div>"
        f"<div class='fact'><b>{esc(ev_text)}</b>"
        f"<span>Price value</span></div>"
        f"<div class='fact'><b>{esc(kickoff_short(v))} Nigerian time</b>"
        f"<span>Kickoff</span></div></div>"
        f"<details><summary>Why this pick</summary>{body}</details>"
        f"{raw_html}{inv_html}</article>")


def _load_gated_slips():
    """Load the gated slips.json as the report's slip table.

    --use-existing-slips mode (7 Dec 2026 board fix, staged as a live
    mode): the slips.json on disk is the board of record. It was gated
    by hand after the builder ran -- Tier 1 re-ranked by combined_score
    (the builder ranks Tier 1 by ĉ, which the checklist's slip-build
    item rejects), junior legs removed and their pools re-filled (the
    builder has no senior filter), and the Overnight slip restored to
    its early-pass form (the two 00:30 fixtures are KEEP_LABELLED /
    NOT_SUPPORTED in the promoted verdicts, so the builder cannot emit
    them). Calling build_slips() here would regenerate slips.json from
    the verdicts and reintroduce those defects, and re-serialising the
    file would change its bytes and make the checklist's recorded board
    fingerprint read stale (D3). So the report renders from the gated
    file, and main() never writes slips.json in this mode.

    Fail closed, never fail open: a missing, unreadable, corrupt, or
    misshapen gated file raises ValueError and the build stops before
    any output is written -- a half-rendered report must never stand
    in for the gated board. (The module-level load() is fail-open by
    design, so this loader reads the file directly instead of using
    it.) A slip with no legs is allowed -- it renders as a visible
    row -- but the file itself must carry a non-empty 'slips' list.

    leg_summaries use the same format build_slips() uses; no category
    sets mark_ladder, so no ladder suffix applies.
    """
    path = os.path.join(BASE, "slips.json")
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except OSError as e:
        raise ValueError(
            "--use-existing-slips: cannot read gated slips file %s: %s"
            % (path, e)) from e
    except json.JSONDecodeError as e:
        raise ValueError(
            "--use-existing-slips: gated slips file %s is not valid JSON: %s"
            % (path, e)) from e
    if not isinstance(doc, dict) or not isinstance(doc.get("slips"), list):
        raise ValueError(
            "--use-existing-slips: gated slips file %s must be an object "
            "with a 'slips' list" % path)
    if not doc["slips"]:
        raise ValueError(
            "--use-existing-slips: gated slips file %s has an empty "
            "'slips' list -- nothing to render" % path)
    # Board proof records ride in the gated document. Rendering
    # from existing slips dropped them, so the report printed
    # the coverage census as missing although slips.json
    # carried it (24 Dec 2026).
    global LAST_EMPTY_MAJORITY_GATE, LAST_FIXTURE_COVERAGE
    global LAST_EMPTY_SLIPS, LAST_FIXTURE_APPEARANCES
    global LAST_FUNNEL_CENSUS
    LAST_FIXTURE_COVERAGE = doc.get("fixture_coverage")
    LAST_EMPTY_MAJORITY_GATE = doc.get("empty_majority_gate")
    LAST_EMPTY_SLIPS = doc.get("empty_slips")
    LAST_FIXTURE_APPEARANCES = doc.get("fixture_appearances")
    slips = []
    for s in doc["slips"]:
        if not isinstance(s, dict) or not isinstance(s.get("name"), str) \
                or not s["name"]:
            raise ValueError(
                "--use-existing-slips: every slip in %s needs a non-empty "
                "string 'name'" % path)
        legs = s.get("legs")
        if not isinstance(legs, list):
            raise ValueError(
                "--use-existing-slips: slip %r in %s needs a 'legs' list"
                % (s.get("name"), path))
        for v in legs:
            if not isinstance(v, dict):
                raise ValueError(
                    "--use-existing-slips: slip %r in %s has a leg that "
                    "is not an object" % (s.get("name"), path))
            for k in ("home", "away", "market", "outcome"):
                if not isinstance(v.get(k), str) or not v[k]:
                    raise ValueError(
                        "--use-existing-slips: slip %r in %s has a leg "
                        "missing a non-empty string %r"
                        % (s.get("name"), path, k))
            for k in ("odds", "confidence"):
                if not isinstance(v.get(k), (int, float)) \
                        or isinstance(v.get(k), bool):
                    raise ValueError(
                        "--use-existing-slips: slip %r in %s has a leg "
                        "with a non-numeric %r"
                        % (s.get("name"), path, k))
        for k in ("combined_odds", "hit_rate"):
            val = s.get(k)
            if val is not None and (not isinstance(val, (int, float))
                                    or isinstance(val, bool)):
                raise ValueError(
                    "--use-existing-slips: slip %r in %s has a non-numeric "
                    "%r" % (s.get("name"), path, k))
        slips.append({
            "name": s["name"],
            "category": s.get("category"),
            "note": s.get("note") or "",
            "legs": legs,
            "leg_summaries": [
                f"{v['home']} v {v['away']} — {_display_market_name(v['market'], v.get('specifier'))} {v['outcome']} @ {fmt_odds(v['odds'])} ({v['confidence']}%)"
                for v in legs
            ],
            "combined_odds": s.get("combined_odds"),
            "hit_rate": s.get("hit_rate"),
        })
    return slips



# F-308 (11 Dec 2026): market-diversity evidence + guard. Threshold
# basis: the largest single-family share on the historical boards
# with family data (2 Dec halves 20.8%, 10 Dec halves 31.0%, 11 Dec
# 1x2 27.3%) — 35% sits above every observed board, so a flag means
# a genuinely new concentration, not normal variation. The guard
# FLAGS and requires the reason printed below; it never forces
# diversity against value.
DIVERSITY_SHARE_FLAG = 0.35


def market_diversity(verdicts, events=None):
    """Family distribution of selections + priced/offered coverage.

    Returns counts/shares per market_family, the priced-family
    coverage (evaluated_families best_line present), the offered
    market count per fixture when events are supplied, and any
    family over DIVERSITY_SHARE_FLAG with its share. Catalogue-only
    markets (player props, exact-score and other markets with no
    model/data behind them) are named in the render, not priced
    here — pricing them without data would invent edges."""
    sel = [v for v in verdicts if v.get("verdict") == "SELECTION"]
    counts = Counter(v.get("market_family") or "unknown" for v in sel)
    n = len(sel)
    shares = {f: (c / n if n else 0.0) for f, c in counts.items()}
    priced = Counter()
    for v in sel:
        for fam, info in (v.get("evaluated_families") or {}).items():
            if isinstance(info, dict) and info.get("best_line"):
                priced[fam] += 1
    offered = []
    for e in events or []:
        if isinstance(e, dict):
            ms = ((e.get("odds") or {}).get("markets")
                  or e.get("markets") or [])
            offered.append(len(ms))
    offered.sort()
    median_offered = (offered[len(offered) // 2] if offered else None)
    flagged = sorted(((f, shares[f]) for f in counts
                      if shares[f] > DIVERSITY_SHARE_FLAG),
                     key=lambda t: -t[1])
    # F-333: halves+both_halves are one super-family (one model
    # basis); 43.1% + 27.5% = 70.6% on the 11 Dec fresh board hid
    # behind two family names.
    halves_n = counts.get("halves", 0) + counts.get("both_halves", 0)
    halves_share = halves_n / n if n else 0.0
    if halves_share > DIVERSITY_SHARE_FLAG:
        flagged.append(("halves+both_halves (super-family)",
                        halves_share))
    return {"selections": n, "counts": dict(counts),
            "halves_superfamily_share": halves_share,
            "shares": shares, "priced_coverage": dict(priced),
            "priced_families": len(priced),
            "median_offered_markets": median_offered,
            "flagged": flagged,
            "threshold": DIVERSITY_SHARE_FLAG}


def market_diversity_section(verdicts, events=None):
    d = market_diversity(verdicts, events)
    rows = "".join(
        "<tr><td>%s</td><td>%d</td><td>%.1f%%</td><td>%d</td></tr>"
        % (esc(fam), c, 100.0 * d["shares"][fam],
           d["priced_coverage"].get(fam, 0))
        for fam, c in sorted(d["counts"].items(),
                             key=lambda kv: -kv[1]))
    flag_html = ""
    for fam, share in d["flagged"]:
        flag_html += (
            "<p class='note'><b>Diversity flag:</b> %s is %.1f%% of "
            "%d selections, over the %.0f%% guard threshold. Reason "
            "required: this concentration must be explained by "
            "per-fixture best-vs-chosen edge deltas (value genuinely "
            "sitting there), not by story order or pool starvation "
            "— see F-308.</p>"
            % (esc(fam), 100.0 * share, d["selections"],
               100.0 * d["threshold"]))
    offered = d["median_offered_markets"]
    offered_txt = ("median %d offered markets per fixture; "
                   % offered) if offered is not None else ""
    return (
        "<h2 id=\"diversity\">Market diversity</h2>\n"
        "<p class='sub'>%s%d market families priced (best line "
        "evaluated per fixture). The remaining offered markets are "
        "catalogue-only: player props and other markets with no "
        "player/event model or data behind them are not priced, "
        "because an edge invented without data is worse than no "
        "price. Each fixture's analysis pick is the max interim-confidence edge "
        "among its story-aligned gated markets (F-308).</p>\n"
        "<table><tr><th>Family</th><th>Selections</th><th>Share</th>"
        "<th>Fixtures priced</th></tr>%s</table>\n%s"
        % (offered_txt, d["priced_families"], rows, flag_html))



def _payload_coverage_html(coverage):
    """Audit fix 8: non-empty payload share per acquired family.

    Present/file-count coverage overstates usable data (empty
    shells: averagesquad 911/1250 empty on 13 Dec 2026), so the
    board quotes usable share first. Fail-open with a plain
    unavailable line when coverage.json predates payload_coverage.
    """
    payload = (coverage or {}).get("payload_coverage")
    if not isinstance(payload, dict) or not payload:
        return ("<h3>Payload coverage (non-empty share)</h3>"
                "<p class='note'>Payload coverage unavailable: "
                "coverage.json carries no payload_coverage "
                "(non-empty payload share per family); present/"
                "file-count shares overstate usable coverage.</p>")
    rows = []
    for family, row in sorted(
            payload.items(),
            key=lambda kv: (kv[1] or {}).get("nonempty_share", 0.0)
            if isinstance(kv[1], dict) else 0.0):
        if not isinstance(row, dict):
            continue
        rows.append(
            f"<tr><td>{esc(family)}</td><td>{esc(row.get('unit', ''))}</td>"
            f"<td>{row.get('nonempty', '?')}/{row.get('total', '?')}</td>"
            f"<td>{(row.get('nonempty_share') or 0) * 100:.1f}%</td>"
            f"<td>{row.get('present', '?')}/{row.get('total', '?')} "
            f"({(row.get('present_share') or 0) * 100:.1f}%)</td>"
            f"<td>{row.get('empty_shell', '?')}</td></tr>")
    decisions = (coverage or {}).get("known_not_called_endpoints") or []
    decision_line = ""
    if decisions:
        decision_line = (
            "<p class='note'>Known-not-called endpoints (decision on "
            "record, reference-only/unavailable, never pick inputs): "
            + esc("; ".join(
                f"{d.get('id')}={d.get('status')}"
                for d in decisions if isinstance(d, dict)))
            + ".</p>")
    return ("<h3>Payload coverage (non-empty share)</h3>"
            "<p class='note'>Usable = payload carries the section "
            "analysis reads; present = a doc was stored. Empty "
            "shells are a book-side data limit, recorded not "
            "invented.</p>"
            "<table><thead><tr><th>Family</th><th>Unit</th>"
            "<th>Non-empty</th><th>Usable share</th><th>Present</th>"
            "<th>Empty shells</th></tr></thead><tbody>"
            + "".join(rows) + "</tbody></table>" + decision_line)


def xg_truth_line(verdicts, run_dir=None):
    """Engine xG count and APWin shadow coverage, never blended.

    15 Dec 2026: engine xG 0/105 selections while APWin shadow
    covered 40.2% of teams (86/214) and 32.7% of fixtures with both
    teams. Quoting 40.2% as xG coverage without the shadow label
    would claim an engine input that does not exist."""
    sels = [v for v in verdicts or [] if isinstance(v, dict)
            and v.get("verdict") == "SELECTION"]
    # Allowlist only (review finding 6): an unknown/missing kind is
    # goals-only, never engine xG by elimination.
    engine = sum(1 for v in sels
                 if str(v.get("xg_kind") or "none").strip().lower()
                 in ("real", "measured", "proxy", "proxy_shots",
                     "shots-proxy", "mirrored", "copied")
                 and str(v.get("xg_source") or "").strip().lower()
                 != "apwin")
    goals_only = len(sels) - engine
    line = ("xG: engine xG %d/%d selections; goals-only on %d/%d "
            "selections (no engine xG input, labelled goals-only)"
            % (engine, len(sels), goals_only, len(sels)))
    cov = None
    try:
        with open(os.path.join(run_dir or BASE,
                               "apwin_xg_shadow.json")) as f:
            cov = (json.load(f) or {}).get("coverage") or {}
    except Exception:
        cov = None
    if cov:
        line += ("; APWin shadow only: %s%% of teams (%s/%s), "
                 "%s%% of full fixtures with both teams (%s/%s full "
                 "fixtures, unique eventIds; verdict-population "
                 "count in board honesty below); "
                 "affects selections: no" % (
                     cov.get("teams_pct"), cov.get("teams_covered"),
                     cov.get("teams"), cov.get("fixtures_both_pct"),
                     cov.get("fixtures_both_teams"),
                     cov.get("fixtures")))
    else:
        line += ("; APWin shadow coverage not recorded in run "
                 "folder; affects selections: no")
    return line


def evidence_direction_monitor_line(verdicts):
    """Items 8-9 board face monitor (16 Dec 2026 review).

    One line, every board: SUPPORTED share, goals-only xG count,
    opposite-favourite share of side-classifiable selections,
    plus-line share of handicap selections (35% handicap cap
    named), and every family share. Denominators always printed;
    missing stamps read as unclassifiable, never as zero tilt.
    Monitor only: no pick changes here, caps stay in slip build.
    """
    sels = [v for v in verdicts or [] if isinstance(v, dict)
            and v.get("verdict") == "SELECTION"]
    n = len(sels)
    if not n:
        return ("Evidence and direction monitor: 0 selections; "
                "SUPPORTED, opposite-favourite, plus-line handicap "
                "and family shares not applicable.")
    try:
        import direction_caps as _dc
    except Exception:
        _dc = None
    supported = audited = 0
    classifiable = opposite = 0
    handicap = plus = 0
    families = Counter()
    for v in sels:
        # Finding 4: malformed audit/family shapes read as missing,
        # never crash the board face.
        _audit, _accepted, _stale = _accepted_audit(v)
        if _accepted:
            audited += 1
            if _accepted == "SUPPORTED":
                supported += 1
        fam_raw = v.get("market_family") or v.get("family")
        fam = fam_raw.strip().lower().replace(" ", "_") \
            if isinstance(fam_raw, str) and fam_raw.strip() \
            else "unknown"
        families[fam] += 1
        opp = v.get("opposite_favourite")
        pl = v.get("plus_line")
        cls_pl = None
        if _dc is not None:
            # Finding 3: re-derived classification wins over a
            # stale stamp; the stamp is fallback only.
            cls = _dc.classify(v)
            if isinstance(cls.get("opposite_favourite"), bool):
                opp = cls["opposite_favourite"]
            cls_pl = cls.get("plus_line")
            if isinstance(cls_pl, bool):
                pl = cls_pl
        if isinstance(opp, bool):
            classifiable += 1
            opposite += 1 if opp else 0
        # A stamped plus_line=False on a totals pick is not a
        # handicap leg; denominator is handicap selections only.
        if "handicap" in fam or cls_pl is not None:
            handicap += 1
            plus += 1 if pl is True else 0
    def share(a, b):
        return "%.1f%%" % (100.0 * a / b) if b else "n/a"
    fam_text = ", ".join(
        "family %s %d/%d (%s)" % (fam, c, n, share(c, n))
        for fam, c in sorted(families.items(), key=lambda kv: -kv[1]))
    # Findings 1-2, 5: caps named on their real bases. The
    # plus-line cap is 35% of all legs (direction_caps), so that
    # basis prints beside the handicap-only share; SUPPORTED
    # prints its audited/unaudited split.
    return (
        "Evidence and direction monitor: SUPPORTED %d/%d (%s), "
        "audited %d/%d, unaudited %d; %s; "
        "opposite-favourite %d/%d (%s) of side-classifiable "
        "selections (opposite cap 50%% per slip); plus-line "
        "handicap %d/%d (%s) of handicap selections, %d/%d (%s) "
        "of all selections (plus-line cap 35%% of all legs per "
        "slip); %s (family cap 35%% per slip). "
        "Tilt is monitored, not proven: no direction rule change "
        "until paired shadow bars clear."
        % (supported, n, share(supported, n), audited, n,
           n - audited, xg_truth_line(sels), opposite,
           classifiable, share(opposite, classifiable), plus,
           handicap, share(plus, handicap), plus, n,
           share(plus, n), fam_text))


def arbiter_disclosure_line(verdicts, slips):
    try:
        return _arbiter_disclosure_line(verdicts, slips)
    except Exception:
        return _arbiter_disclosure_line([], [])


def _arbiter_disclosure_line(verdicts, slips):
    """Plain Arbiter judge and exact-leg support disclosure.

    Counts come only from Arbiter stamps on verdict rows and from
    exact slip leg support composition. A degraded deterministic
    fallback is named as degraded and is never judge approval. A
    missing stamp is named unavailable and is never read as a model
    check.
    """
    stamps = []
    for verdict in verdicts or []:
        if isinstance(verdict, dict) and isinstance(
                verdict.get("arbiter"), dict):
            stamps.append(verdict["arbiter"])
    if not stamps:
        return ("Arbiter fact-check disclosure unavailable: "
                "no Arbiter stamp on these verdict rows, so "
                "no model fact check is claimed.")
    total = len(stamps)
    try:
        import arbiter_core as _arbiter_core
    except ImportError:
        from files import arbiter_core as _arbiter_core
    def cohort_of(stamp):
        # One coherent judge group validator, shared with the
        # census, producer, and settlement. A missing, invalid,
        # or contradictory cohort counts as unknown everywhere
        # and is never inferred from the route.
        return _arbiter_core.coherent_judge_cohort(stamp)
    model_ran = sum(
        1 for stamp in stamps
        if cohort_of(stamp) in (
            "judge", "deterministic_fallback_degraded")
        and stamp.get("model_fact_check_ran") is True)
    judge_decided = sum(
        1 for stamp in stamps if cohort_of(stamp) == "judge")
    fallback = sum(
        1 for stamp in stamps
        if cohort_of(stamp) == "deterministic_fallback_degraded")
    fast = sum(
        1 for stamp in stamps if cohort_of(stamp) == "no_trigger")
    fallback_model_ran = sum(
        1 for stamp in stamps
        if cohort_of(stamp) == "deterministic_fallback_degraded"
        and stamp.get("model_fact_check_ran") is True)
    fallback_model_note = (
        "a model fact check ran on %d of those fallback fixtures "
        "but did not decide them" % fallback_model_ran
        if fallback_model_ran else
        "no model fact check ran on those fallback fixtures")
    triggered = sum(
        1 for stamp in stamps
        if cohort_of(stamp) in (
            "judge", "deterministic_fallback_degraded"))
    known_triggers = {
        "disagreement", "low_margin", "no_bet_vs_pick",
        "conflicting_or_unverifiable_evidence", "odds_anomaly",
        "agreement_audit_sample"}
    trigger_counts = Counter()
    for stamp in stamps:
        if cohort_of(stamp) not in (
                "judge", "deterministic_fallback_degraded"):
            continue
        values = stamp.get("judge_triggers")
        if not isinstance(values, (list, tuple)):
            continue
        for trigger in dict.fromkeys(
                value if isinstance(value, str)
                and value in known_triggers else "unknown_trigger"
                for value in values):
            trigger_counts[trigger] += 1
    trigger_text = ", ".join(
        "%s %d" % (trigger, count)
        for trigger, count in sorted(trigger_counts.items())) or "none"
    known_causes = {
        "credential_route_not_configured",
        "credential_route_unavailable", "token_pass_not_purchased",
        "judge_route_disabled", "judge_route_dark_slot_required",
        "judge_route_misconfigured",
        "authentication_failed", "rate_limited",
        "provider_unavailable", "provider_rejected_request",
        "timeout", "network_unavailable", "malformed_response",
        "circuit_open", "unavailable", "out_of_token",
        "no_judge_checker_injected", "judge_verdict_unusable",
        "abstain_twice", "invalid_twice", "prompt_blocked",
        "response_truncated", "model_not_found"}
    causes = Counter(
        (stamp.get("judge_error_kind")
         or stamp.get("judge_fallback_cause"))
        if isinstance(
            stamp.get("judge_error_kind")
            or stamp.get("judge_fallback_cause"), str)
        and (stamp.get("judge_error_kind")
             or stamp.get("judge_fallback_cause")) in known_causes
        else "unknown_cause"
        for stamp in stamps
        if cohort_of(stamp) == "deterministic_fallback_degraded"
        and (stamp.get("judge_error_kind")
             or stamp.get("judge_fallback_cause")))
    cause_text = ", ".join(
        "%s %d" % (cause, count)
        for cause, count in sorted(causes.items())) or "none named"
    # One reader allowlist source in arbiter_core, shared with
    # the producer judge contract, so dark routes are named
    # here instead of printing unknown beside the model.
    known_routes = set(_arbiter_core.JUDGE_READER_ROUTES)
    routes = Counter(
        stamp.get("judge_route")
        if isinstance(stamp.get("judge_route"), str)
        and stamp.get("judge_route") in known_routes
        else "unknown_route"
        for stamp in stamps
        if stamp.get("judge_route")
        and cohort_of(stamp) is not None)
    route_text = ", ".join(
        "%s %d" % (route, count)
        for route, count in sorted(routes.items())) or "none named"
    latencies = sorted(
        float(stamp["judge_latency_ms"]) for stamp in stamps
        if cohort_of(stamp) in (
            "judge", "deterministic_fallback_degraded")
        and isinstance(stamp.get("judge_latency_ms"), (int, float))
        and not isinstance(stamp.get("judge_latency_ms"), bool)
        and stamp.get("judge_model_attempted") is True
        and stamp["judge_latency_ms"] == stamp["judge_latency_ms"]
        and 0 <= stamp["judge_latency_ms"] <= 3_600_000)
    latency_text = (
        "mean %.1f milliseconds, ninety-fifth percentile %.1f "
        "milliseconds, maximum %.1f milliseconds over %d stamped "
        "fixtures with recorded judge latency" % (
            sum(latencies) / len(latencies),
            latencies[max(0, int(0.95 * len(latencies) + 0.999999) - 1)],
            latencies[-1], len(latencies))
        if latencies else "not recorded")
    known_providers = set(_arbiter_core.JUDGE_READER_PROVIDERS)
    def safe_model(stamp):
        # The shared sanitiser decides the recorded model name,
        # so a safe controlled fake or injected judge model that
        # producer, settlement, and score surfaces preserve is
        # named here too instead of hidden.
        model = _arbiter_core.sanitise_judge_labels(
            stamp)["judge_model"]
        return model or "model not named"
    provider_models = Counter(
        "%s/%s" % (
            stamp.get("judge_provider")
            if isinstance(stamp.get("judge_provider"), str)
            and stamp.get("judge_provider") in known_providers
            else "provider not named",
            safe_model(stamp))
        for stamp in stamps if cohort_of(stamp) == "judge")
    provider_model_text = ", ".join(
        "%s %d" % (name, count)
        for name, count in sorted(provider_models.items())) or "none named"
    _decided_proof, _gate_proof = \
        _arbiter_core.token_pass_purchase_proofs(stamps)
    _purchase_state = _arbiter_core.token_pass_purchase_state(
        stamps)
    kimi_decided = _purchase_state is True
    # Mixed boards word Kimi by its own count only. Intended
    # launch judge and actual deciding provider stay separate:
    # a Gemini decided fixture beside a Kimi decided fixture
    # must never read as Kimi deciding the judge fixtures as
    # a whole.
    _kimi_decided_count = sum(
        1 for stamp in stamps
        if _arbiter_core.token_pass_purchase_proofs(
            [stamp])[0])
    _judge_decided_count = sum(
        1 for stamp in stamps
        if cohort_of(stamp) == "judge")
    gemini_attempted = any(
        cohort_of(stamp) in (
            "judge", "deterministic_fallback_degraded")
        and "gemini_testing" in (
            stamp.get("judge_route"),
            stamp.get("judge_route_attempted"))
        for stamp in stamps)
    kimi_gate = _purchase_state is False
    _contradictory_purchase = _decided_proof and _gate_proof
    if _contradictory_purchase:
        token_pass_note = (
            "Kimi through Token Pass Plus is the intended launch "
            "judge, the stamps carry contradictory purchase proof "
            "and do not prove the Token Pass Plus purchase state, "
            "and degraded fallback is not judge approval")
    elif kimi_decided:
        token_pass_note = (
            "Kimi through Token Pass Plus decided %d of %d "
            "judge fixtures counted above, and degraded "
            "fallback is not judge approval"
            % (_kimi_decided_count, _judge_decided_count))
    elif kimi_gate:
        token_pass_note = (
            "Kimi through Token Pass Plus is the intended launch "
            "judge and Token Pass Plus has not been purchased, so "
            + ("Gemini is the testing route and "
               if gemini_attempted else "")
            + "degraded fallback is not judge approval")
    elif gemini_attempted:
        token_pass_note = (
            "Kimi through Token Pass Plus is the intended launch "
            "judge, the stamps do not prove the Token Pass Plus "
            "purchase state, Gemini is the testing route, and "
            "degraded fallback is not judge approval")
    else:
        token_pass_note = (
            "Kimi through Token Pass Plus is the intended launch "
            "judge, the stamps do not prove the Token Pass Plus "
            "purchase state, and any degraded fallback on this "
            "board is not judge approval")
    _live_stamps = [
        stamp for stamp in stamps if cohort_of(stamp) in (
            "judge", "deterministic_fallback_degraded",
            "no_trigger")]
    agreements = sum(1 for stamp in _live_stamps
                     if _arbiter_core.agreement_fact(stamp))
    override_rows = [
        stamp for stamp in stamps
        if cohort_of(stamp) == "judge"
        and isinstance(
            stamp.get("judge_overrode_deterministic"), bool)]
    overrides = sum(
        1 for stamp in override_rows
        if stamp.get("judge_overrode_deterministic"))

    def percent(numerator, denominator):
        return ("%.1f%%" % (100.0 * numerator / denominator)
                if denominator else "not available")

    judge_line = (
        "Arbiter fact check: model fact check ran on %d of %d "
        "stamped fixtures; judge decided %d; degraded deterministic "
        "fallback decided %d of %d stamped fixtures and %d of %d "
        "triggered fixtures, so fallback rate %s and that fallback "
        "is not judge approval and %s; "
        "deterministic fast path decided %d of %d with no trigger; "
        "agreement rate %s (%d of %d); override rate %s (%d of %d "
        "judge decisions changed the deterministic winner); routes: "
        "%s; providers and models: %s; triggers: %s; fallback "
        "causes: %s; judge latency %s; %s. "
        % (model_ran, total, judge_decided, fallback, total,
           fallback, triggered,
           percent(fallback, triggered), fallback_model_note,
           fast, total,
           percent(agreements, len(_live_stamps)), agreements,
           len(_live_stamps),
           percent(overrides, len(override_rows)), overrides,
           len(override_rows), route_text, provider_model_text,
           trigger_text, cause_text, latency_text, token_pass_note))
    totals = {"legs": 0, "supported": 0, "weakly_supported": 0,
              "unverifiable": 0, "not_supported": 0,
              "missing_verdict": 0, "leg_mismatch": 0}
    try:
        import engine_selfcheck
        composition = engine_selfcheck.support_composition(
            slips, verdicts)
        for counts in composition.values():
            for key in totals:
                totals[key] += int(counts.get(key) or 0)
    except Exception:
        return (judge_line
                + "Exact slip leg support composition unavailable, "
                  "so no support share is claimed.")
    return (
        judge_line
        + "Verifier exact slip legs %d: supported %d, weakly "
          "supported %d, unverifiable %d, not supported %d, missing "
          "verdict %d, leg mismatch %d. An alternative market leg "
          "does not inherit the final pick audit. Weak support is a "
          "printed label and ranking penalty under C-plus. It does "
          "not by itself remove a leg, and this board is not called "
          "verifier supported from these counts alone."
        % (totals["legs"], totals["supported"],
           totals["weakly_supported"], totals["unverifiable"],
           totals["not_supported"], totals["missing_verdict"],
           totals["leg_mismatch"]))


def ad_wiring_section(verdicts, slips, events, coverage=None,
                      enrichment=None):
    """Batches B/C/D board sections: slip eligibility summary_lines,
    board honesty (coherence, odds age, category contents), market
    pricing coverage table, and selection family distribution.
    Every block fail-open with a plain unavailable line."""
    parts = ["<h2 id='board-honesty'>Board honesty, eligibility and coverage</h2>"]
    # The full monitor line is audit detail. Visible prose
    # stays short and the complete line sits in a closed
    # details element, so the rendered board never carries
    # one scattered internal text block.
    parts.append("<p>%s</p>" % esc(
        arbiter_disclosure_line(verdicts, slips)))
    try:
        import data_consumption_census as _dcc
        parts.append("<p>%s</p>" % esc(
            _dcc.census_line(verdicts, events)))
    except Exception:
        parts.append("<p>Data consumption census unavailable: "
                     "module failed to load, counts not claimed.</p>")
    try:
        import aimode_gapfill as _agf
        parts.append("<p>%s</p>" % esc(
            _agf.report_line(events, verdicts)))
    except Exception:
        parts.append("<p>Gap-fill consumption line unavailable: "
                     "module failed to load, counts not claimed.</p>")
    try:
        import aimode_consumption_census as _acc
        _aimode_summary = load("google_ai_mode.json", None)
        _aimode_census = _acc.build_aimode_consumption_census(
            records=(slips or {}).get("aimode_consumption_records")
            if isinstance(slips, dict) else None,
            verdicts=verdicts, events=events, slips=slips,
            summary=_aimode_summary)
        parts.append(_acc.render_aimode_consumption_html(
            _aimode_census))
        _appendix = _acc.render_provenance_appendix_html(
            _aimode_census)
        if _appendix:
            parts.append(_appendix)
    except Exception:
        parts.append("<p>AI Mode backfill census unavailable: "
                     "module failed to load, counts not claimed.</p>")
    parts.append(
        "<details><summary>Evidence and direction monitor"
        "</summary><p>%s</p></details>" % esc(
            evidence_direction_monitor_line(verdicts)))
    if data_honesty is not None:
        _r = data_honesty.board_rates(verdicts)
        parts.append(
            "<p>Story exact-match %s/%s, fallthrough-only %s, "
            "story-aligned %s/%s, disagrees %s, pivoted %s "
            "(unrecorded %s), self-check agree %s/%s "
            "(contradicted %s), %s.</p>" % (
                _r["story_exact_match"], _r["selections"],
                _r.get("story_fallthrough_only"),
                _r.get("story_aligned"), _r["selections"],
                _r.get("story_disagrees"), _r.get("pivoted"),
                _r.get("pivoted_unrecorded"),
                _r["selfcheck_agree"], _r["selections"],
                _r["selfcheck_contradicted"], esc(_r["label"])))
        _sup_share = _r.get("evidence_supported_share")
        parts.append(
            "<p>Evidence audit SUPPORTED %s/%s (%s); counts %s.</p>" % (
                _r.get("evidence_supported"), _r["selections"],
                ("%.1f%%" % (100 * _sup_share))
                if _sup_share is not None else "Not publicly available",
                esc(str(_r.get("evidence_audit_counts") or {}))))
        # Finding 6: xG truth line rides in the monitor above,
        # printed once, not again here.
    if LAST_ELIGIBILITY_LINES:
        parts.append("<h3>Slip eligibility</h3><ul>" + "".join(
            f"<li>{esc(line)}</li>" for line in LAST_ELIGIBILITY_LINES)
            + "</ul>")
    else:
        parts.append("<p class='note'>Slip eligibility summary unavailable "
                     "for this board.</p>")
    if board_honesty is not None:
        try:
            retrieved = None
            for ev in events or []:
                retrieved = ((ev.get("odds") or {}).get("retrieved_at")
                             or retrieved)
                if retrieved:
                    break
            report = board_honesty.board_honesty_report(
                verdicts, slips=slips, odds_retrieved_at=retrieved,
                delivered_at=datetime.now(timezone.utc).isoformat())
            parts.append(details_block(
                "Board honesty", board_honesty.render_text(report)))
            comp = report.get("data_completeness") or {}
            parts.append(
                f"<p>Data lines: coverage tiers "
                f"{esc(str(board_presentation.coverage_counts(verdicts, enrichment=enrichment, events={e.get('eventId'): e for e in events or [] if isinstance(e, dict)})['tiers']))}, "
                f"{comp.get('with_data_score')}/"
                f"{comp.get('fixtures')} fixtures with a quality score, "
                f"{comp.get('with_previews')} with preview count "
                f"({comp.get('previews_zero')} zero, "
                f"{comp.get('previews_ge10')} reached 10 sources, "
                f"preview_status unknown on "
                f"{comp.get('preview_status_unknown')}), "
                f"expected goals basis "
                f"{esc(str(comp.get('xg_basis_counts')))}, "
                f"thin-data {comp.get('thin_data')}.</p>")
            _dl = report.get("data_lines") or []
            if _dl:
                parts.append(
                    "<details><summary>Per-fixture data lines "
                    f"({len(_dl)})</summary><ul>" + "".join(
                        f"<li>{esc(str(l.get('fixture')))} — "
                        f"{esc(str(l.get('text')))}</li>" for l in _dl)
                    + "</ul></details>")
        except Exception as exc:
            parts.append(f"<p class='note'>Board honesty unavailable: "
                         f"{esc(str(exc))}</p>")
    if market_coverage is not None:
        try:
            ev_by_id = {e["eventId"]: e for e in events or []}
            fixtures = []
            for v in verdicts:
                ev = ev_by_id.get(v.get("eventId")) or {}
                markets = (ev.get("odds") or {}).get("markets") or []
                fixtures.append({
                    "markets_offered": [m.get("name") for m in markets
                                        if m.get("status") == 0],
                    "evaluated_families": v.get("evaluated_families") or {},
                    "selected_family": (v.get("market_family") if v.get("verdict") == "SELECTION" else None),
                })
            table = market_coverage.render_coverage_table(
                market_coverage.board_coverage(fixtures))
            parts.append(
                "<h3>Market pricing coverage</h3>"
                "<details><summary>Full market pricing coverage "
                "table</summary><pre>" + esc(table)
                + "</pre></details>")
            parts.append(
                "<h3>Corners coverage</h3>"
                "<details><summary>Full corners coverage table"
                "</summary><pre>" + esc(
                    market_coverage.corners_coverage_table(
                        fixtures)) + "</pre></details>")
        except Exception as exc:
            parts.append(f"<p class='note'>Market coverage unavailable: "
                         f"{esc(str(exc))}</p>")
    if candidate_log is not None and edge_log is not None:
        # P0-3 live (14 Dec 2026 override): log every offered
        # (fixture, market, line) into the run folder and print the
        # H3 Edge distribution on the board. Measurement only --
        # fail-open, never blocks or changes the board.
        try:
            run_date = os.path.basename(BASE)
            cands = candidate_log.load_candidates(BASE)
            rows, extra = candidate_log.build_rows(
                events, cands, verdicts, run_date)
            problems = candidate_log.validate_rows(rows, events, verdicts)
            summary = candidate_log.summarise(rows, extra)
            written = candidate_log.write_log(
                rows, os.path.join(BASE, "candidate_log"), run_date)
            if written:
                candidate_log.prune_full_log(
                    os.path.join(BASE, "candidate_log"))
            _expected = sum(1 for _v in verdicts or []
                            if isinstance(_v, dict)
                            and _v.get("verdict") == "SELECTION")
            text = edge_log.render_text(
                edge_log.edge_report(rows,
                                     expected_selected=_expected),
                summary)
            if problems:
                text += "\nCandidate log validation FAIL: " + \
                    "; ".join(problems)
            parts.append(
                "<h3>Edge distribution</h3>"
                "<details><summary>Full edge distribution"
                "</summary><pre>" + esc(text) + "</pre></details>")
        except Exception as exc:
            parts.append(f"<p class='note'>Candidate log / Edge "
                         f"distribution unavailable: "
                         f"{esc(str(exc))}</p>")
    try:
        parts.append(_payload_coverage_html(coverage))
    except Exception as exc:
        parts.append(f"<p class='note'>Payload coverage unavailable: "
                     f"{esc(str(exc))}</p>")
    # Combined reports research grounding owner lane (20 Dec 2026):
    # the statistics inventory spine and the reliability picture
    # print on every board from board data only. Scored picks come
    # from the run folder scores document when scoring has written
    # one; without it the reliability section names the honest gap.
    # Measurement and presentation only: no pick, rank, slip, or
    # code changes here.
    try:
        import stats_inventory_spine
        _picks = None
        try:
            with open(os.path.join(BASE, "scores.json")) as _f:
                _scores = json.load(_f) or {}
            _picks = (_scores.get("picks") or _scores.get("rows")
                      or _scores.get("scored_picks"))
        except Exception:
            _picks = None
        parts.append(stats_inventory_spine.render_html(
            coverage, verdicts, picks=_picks))
    except Exception as exc:
        parts.append(f"<p class='note'>Statistics inventory spine "
                     f"unavailable: {esc(str(exc))}</p>")
    return "\n".join(parts)


# ------------------------------------------------- P0 live board section
# Slice B (14 Dec 2026): rendering only. This section CONSUMES JSON
# outputs other slices/integration may drop in the run folder and
# renders them defensively: every block fail-open with a plain
# "not yet / unavailable" line, nothing invented, absent harm/info
# results are never rendered as OK/passed. It writes no files and
# decides nothing. Expected (all optional) run-folder inputs:
#   claims[_<date>].json            list or {"claims": [...]}
#   information_test[_<date>].json  (aliases: info_test*, incremental_*)
#   devig_shadow[_<date>].json      calibration report or record list
#   goals_rich_harm[_<date>].json   (alias: harm_monitor*, harm_*)
#   bundle_ledger*.jsonl/.json      (alias: daily_bundle_ledger*)
#   candidate_coverage[_<date>].json (alias: candidate_log*)
# Live modules (claims_policy, devig_shadow, goals_rich_harm_monitor,
# daily_bundle_ledger, goat_pricing, information_test) are imported
# when present beside this file; a run-folder copy without them
# still renders from the JSON / static policy thresholds.


def _p0_import(name):
    try:
        __import__(name)
        return sys.modules[name]
    except Exception:
        return None


def _p0_num(x):
    if isinstance(x, bool):
        return None
    if isinstance(x, (int, float)) and math.isfinite(float(x)):
        return float(x)
    return None


def _p0_fmt(x, digits=2):
    n = _p0_num(x)
    return ("%%.%df" % digits) % n if n is not None else "not recorded"


def _p0_find(run_dir, stems, date=None):
    """First parseable JSON/JSONL in run_dir matching stems.

    Returns (filename, data, corrupt_filename). Date-stamped names
    win over undated ones. A corrupt match is reported, not hidden,
    and never crashes the board."""
    if not run_dir or not os.path.isdir(run_dir):
        return None, None, None
    try:
        names = sorted(os.listdir(run_dir))
    except OSError:
        return None, None, None
    cands = []
    for name in names:
        low = name.lower()
        if not (low.endswith(".json") or low.endswith(".jsonl")):
            continue
        if any(low.startswith(stem) for stem in stems):
            cands.append(name)
    # Prefer the run date's file, then shortest (least decorated) name.
    cands.sort(key=lambda n: (0 if date and date in n else 1, len(n), n))
    corrupt = None
    for name in cands:
        path = os.path.join(run_dir, name)
        try:
            with open(path, encoding="utf-8") as f:
                if name.lower().endswith(".jsonl"):
                    data = [json.loads(ln) for ln in f if ln.strip()]
                else:
                    data = json.load(f)
            return name, data, corrupt
        except (OSError, ValueError):
            corrupt = corrupt or name
    return None, None, corrupt


def _p0_unavailable(what, fname=None, corrupt=None, extra=""):
    if corrupt:
        return ("<p class='note'>%s unavailable: %s is in the run "
                "folder but could not be read as JSON. %s</p>"
                % (esc(what), esc(corrupt), esc(extra)))
    return ("<p class='note'>%s: not yet available for this board "
            "(no %s result file in the run folder). %s</p>"
            % (esc(what), esc(fname or "matching"), esc(extra)))


def _p0_live_report(run_dir, date):
    """Integration's p0_live_report.json, or {} (defensive)."""
    _fname, data, _corrupt = _p0_find(run_dir, ("p0_live_report",), date)
    return data if isinstance(data, dict) else {}


def _p0_claims_html(run_dir, date):
    mod = _p0_import("claims_policy")
    min_bin = getattr(mod, "MIN_N_PER_BIN", 300) if mod else 300
    min_days = getattr(mod, "MIN_DAYS", 30) if mod else 30
    min_cov = getattr(mod, "MIN_CLV_COVERAGE", 0.80) if mod else 0.80
    fname, data, corrupt = _p0_find(run_dir, ("claims",), date)
    claims = []
    if isinstance(data, dict):
        claims = data.get("claims") or []
    elif isinstance(data, list):
        claims = data
    by_kind = {}
    rows = []
    for claim in claims if isinstance(claims, list) else []:
        if not isinstance(claim, dict):
            continue
        kind = str(claim.get("kind") or "unknown")
        violations = []
        if mod is not None:
            try:
                violations = list(mod.check_claim(claim))
            except Exception as exc:  # checker itself failed: block
                violations = ["claims checker error: %s" % exc]
        else:
            violations = ["claims_policy module unavailable; claim "
                          "not checked, so not published"]
        if violations:
            # Blocked claim text is withheld, never published.
            status = "BLOCKED — not published: " + "; ".join(violations)
            text = "(withheld)"
        else:
            status = "Allowed by claims policy"
            text = str(claim.get("text") or "")
        by_kind.setdefault(kind, []).append(status)
        rows.append("<tr><td>%s</td><td>%s</td><td>%s</td></tr>"
                    % (esc(kind), esc(text), esc(status)))

    def _status(kind, default):
        got = by_kind.get(kind)
        return "; ".join(got) if got else default

    policy = [
        ("Hit rate (per confidence bin)",
         "&ge;%s resolved per bin, &ge;%s days, with a confidence "
         "interval; sample size printed" % (min_bin, min_days),
         _status("hit_rate", "Not claimed on this board")),
        ("Closing line value",
         "&ge;%.0f%% closing-price coverage; labelled soft "
         "(same-feed reference); tiers never pooled" % (100 * min_cov),
         _status("clv", "Not claimed on this board")),
        ("Return on stakes",
         "Reported only with a confidence interval; never a "
         "promotion or claims gate",
         _status("roi", "Not claimed on this board")),
        ("Forecasting edge",
         "Incremental-information test passed for the claimed league "
         "tier/family; narrowed to exactly where it is proven",
         _status("forecasting_edge",
                 "Not claimed — see information test below")),
        ("Guaranteed-return language", "Never, at any sample size",
         "Not used on this board"),
    ]
    body = "".join("<tr><td>%s</td><td>%s</td><td>%s</td></tr>" % r
                   for r in policy)
    if not rows:
        for row in _p0_live_report(run_dir, date).get(
                "claims_table") or []:
            if not isinstance(row, dict):
                continue
            violations = row.get("violations") or []
            status = ("Allowed by claims policy"
                      if row.get("publishable") and not violations
                      else "Not publishable yet: "
                      + "; ".join(str(v) for v in violations))
            by_kind.setdefault(str(row.get("kind") or "unknown"),
                               []).append(status)
            rows.append("<tr><td>%s</td><td>%s</td><td>%s</td></tr>"
                        % (esc(row.get("kind")), esc(row.get("claim")),
                           esc(status)))
        if rows:
            fname = "p0_live_report.json"
    extra = ""
    if rows:
        extra = ("<p class='sub'>Claims from %s, checked against "
                 "claims_policy:</p><table><tr><th>Kind</th>"
                 "<th>Claim</th><th>Policy result</th></tr>%s</table>"
                 % (esc(fname), "".join(rows)))
    elif corrupt:
        extra = _p0_unavailable("Supplied claims", corrupt=corrupt)
    return ("<h3>Claims table — what may be claimed, on what evidence</h3>"
            "<table><tr><th>Claim</th><th>Minimum evidence</th>"
            "<th>Status on this board</th></tr>%s</table>%s"
            % (body, extra))


def _p0_info_html(run_dir, date):
    fname, data, corrupt = _p0_find(
        run_dir, ("information_test", "info_test",
                  "incremental_information"), date)
    if data is None:
        # Live import: if P0-2's module has landed beside this file,
        # ask it for a result through its known-shape accessors only.
        for mod_name in ("information_test", "incremental_information_test",
                         "info_test"):
            mod = _p0_import(mod_name)
            if mod is None:
                continue
            for fn_name in ("load_result", "latest_result",
                            "result_for_date"):
                fn = getattr(mod, fn_name, None)
                if not callable(fn):
                    continue
                try:
                    data = fn(run_dir) if fn_name != "result_for_date" \
                        else fn(date)
                except Exception:
                    data = None
                if isinstance(data, (dict, list)) and data:
                    fname = "%s.%s()" % (mod_name, fn_name)
                    break
            if data:
                break
    if not isinstance(data, (dict, list)) or not data:
        return ("<h3>Incremental-information test</h3>" + _p0_unavailable(
            "Information-test result", "information_test", corrupt,
            "Until it passes for a tier/family, no forecasting-edge "
            "claim is made for that scope (claims table above). This "
            "is a placeholder, not a pass."))
    if isinstance(data, list):
        data = {"rows": data}
    status = (data.get("status") or data.get("verdict")
              or data.get("result"))
    passed = data.get("passed", data.get("information_test_passed"))
    if status is None and passed is not None:
        status = "passed" if passed else "not passed"
    scalar_names = (
        ("n", "pick count"), ("n_primary", "primary pick count"),
        ("n_picks", "pick count"),
        ("paired_picks", "paired pick count"),
        ("days", "day count"),
        ("days_primary", "primary day count"),
        ("scored_days", "scored day count"),
        ("weight", "learned engine weight"),
        ("w_hat", "learned engine weight"),
        ("generated_at", "generated at"), ("date", "date"))
    scalars = []
    for key, label in scalar_names:
        if data.get(key) is not None:
            scalars.append("%s %s" % (label, data[key]))
    rows_in = []
    for key in ("by_tier", "by_family", "tiers", "families", "groups",
                "results", "rows"):
        val = data.get(key)
        if isinstance(val, dict):
            rows_in = [dict(v, scope=k) if isinstance(v, dict)
                       else {"scope": k, "value": v}
                       for k, v in sorted(val.items())]
            break
        if isinstance(val, list) and val:
            rows_in = [r for r in val if isinstance(r, dict)]
            break
    rows = []
    for r in rows_in[:60]:
        scope = (r.get("scope") or r.get("tier") or r.get("family")
                 or r.get("group") or r.get("name") or "all")
        weight = _p0_num(r.get("weight", r.get("w_hat", r.get(
            "coefficient", r.get("beta")))))
        ci = (r.get("ci") or r.get("w_ci")
              or r.get("confidence_interval"))
        ci_txt = ("[%s, %s]" % (_p0_fmt(ci[0], 3), _p0_fmt(ci[1], 3))
                  if isinstance(ci, (list, tuple)) and len(ci) == 2
                  else "not recorded")
        excl = r.get("excludes_zero", r.get("significant",
                                            r.get("passed")))
        if excl is None and isinstance(ci, (list, tuple)) \
                and len(ci) == 2 and _p0_num(ci[0]) is not None:
            excl = float(ci[0]) > 0
        scope = {"top5": "top five leagues",
                 "mid": "middle leagues",
                 "obscure": "less covered leagues"}.get(
                     scope, scope)
        rows.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td>"
                    "<td>%s</td></tr>" % (
                        esc(scope), _p0_fmt(weight, 3), esc(ci_txt),
                        esc("yes" if excl else "no" if excl is not None
                            else "not recorded"),
                        esc(r.get("n", r.get("n_picks", "not recorded")))))
    table = ("<table><tr><th>League tier or family</th>"
             "<th>Learned engine weight</th>"
             "<th>Confidence interval</th>"
             "<th>Confidence interval excludes zero</th>"
             "<th>Resolved picks</th></tr>%s</table>"
             % "".join(rows)) if rows else ""
    overall = data.get("overall") if isinstance(
        data.get("overall"), dict) else {}
    if overall:
        table += ("<p>Overall: %s resolved picks over %s days, "
                  "learned engine weight %s, confidence interval "
                  "%s, Brier difference %s, log loss difference "
                  "%s, closing line value coverage %s, from the "
                  "same feed and labelled soft.</p>" % (
                      esc(overall.get("n", "not recorded")),
                      esc(overall.get("days", "not recorded")),
                      _p0_fmt(overall.get("w_hat"), 3),
                      esc(str(overall.get("w_ci") or "not recorded")),
                      _p0_fmt(overall.get("brier_diff"), 4),
                      _p0_fmt(overall.get("logloss_diff"), 4),
                      _p0_fmt(overall.get("clv_coverage"), 3)))
    bars = data.get("r12_bars")
    if isinstance(bars, dict) and bars:
        table += ("<p>Sample size requirements: %s of %s days "
                  "and %s of %s paired picks.</p>" % (
            esc(data.get("days_primary", "?")),
            esc(bars.get("min_days", "?")),
            esc(data.get("n_primary", "?")),
            esc(bars.get("min_paired_picks", "?"))))
    recs = data.get("claims_recommendation")
    if isinstance(recs, dict) and recs:
        table += "<ul>" + "".join(
            "<li>%s</li>" % esc(recs[k]) for k in sorted(recs)) + "</ul>"
    extra_names = {
        "brier_decomposition": "Brier score breakdown",
        "null_baselines": "no information comparison lines",
        "murphy_decomposition": "Murphy score breakdown",
        "murphy_engine": "Murphy score for the engine"}
    extras = [extra_names[k] for k in extra_names
              if data.get(k) or overall.get(k)]
    extra = (" Also recorded: %s." % ", ".join(extras)) if extras else ""
    return ("<h3>Incremental-information test</h3>"
            "<p>Result from %s: <b>%s</b>%s.%s Edge claims are "
            "narrowed to scopes whose confidence interval "
            "excludes zero.</p>%s"
            % (esc(fname), esc(status or "status not recorded"),
               (" (" + esc("; ".join(scalars)) + ")") if scalars else "",
               esc(extra), table))


def _p0_edge_html(verdicts):
    edges = []
    for v in verdicts or []:
        if not isinstance(v, dict) or v.get("verdict") != "SELECTION":
            continue
        e = _p0_num(v.get("value_edge"))
        if e is not None:
            edges.append(e)
    if not edges:
        return ("<h3>Edge distribution</h3><p class='note'>Edge "
                "distribution unavailable: no selection on this "
                "board carries a numeric claimed value edge.</p>")
    edges.sort()
    n = len(edges)

    def pct(p):
        # Nearest-rank percentile, stated so the board is auditable.
        k = max(1, math.ceil(p / 100.0 * n))
        return edges[k - 1]

    bins = [("< -5", lambda e: e < -5), ("-5 to 0", lambda e: -5 <= e < 0),
            ("0 to 2", lambda e: 0 <= e < 2), ("2 to 5", lambda e: 2 <= e < 5),
            ("5 to 10", lambda e: 5 <= e < 10), (">= 10", lambda e: e >= 10)]
    rows = "".join(
        "<tr><td>%s points</td><td>%d</td><td>%.1f%%</td></tr>"
        % (esc(label), c, 100.0 * c / n)
        for label, test in bins
        for c in [sum(1 for e in edges if test(e))])
    pos = sum(1 for e in edges if e > 0)
    big = sum(1 for e in edges if e >= 10)
    return ("<h3>Edge distribution, claimed value edge, "
            "selections only</h3>"
            "<p>%d selections with a recorded edge; median %+.1f points, "
            "mean %+.1f, tenth percentile %+.1f, twenty fifth percentile %+.1f, "
            "seventy fifth percentile %+.1f, ninetieth percentile %+.1f, "
            "minimum %+.1f, maximum %+.1f, nearest rank "
            "percentiles. "
            "%d of %d (%.1f%%) claim a positive edge; %d claim at least 10 points "
            "and carry the board's large-edge flag. Claimed edge is "
            "the model's own number, not proven edge — see the "
            "information test. The candidate row distribution "
            "(every priced candidate, edge component floored/capped "
            "shares) is in Board honesty above; this table is the "
            "shipped selections only.</p>"
            "<table><tr><th>Claimed edge</th><th>Selections</th>"
            "<th>Share</th></tr>%s</table>"
            % (n, pct(50), sum(edges) / n, pct(10), pct(25), pct(75),
               pct(90), edges[0], edges[-1], pos, n, 100.0 * pos / n,
               big, rows))


def _p0_devig_html(run_dir, date, verdicts):
    pricing = _p0_import("goat_pricing")
    live = getattr(pricing, "LIVE_DEVIG_METHOD", None) if pricing else None
    shadow_mod = _p0_import("devig_shadow")
    prereg = getattr(shadow_mod, "PREREG", {}) if shadow_mod else {}
    shadow_method = prereg.get("shadow_method") if isinstance(prereg, dict) \
        else None
    basis = Counter(str(v.get("edge_basis") or "implied")
                    for v in verdicts or []
                    if isinstance(v, dict)
                    and v.get("verdict") == "SELECTION")
    fname, data, corrupt = _p0_find(
        run_dir, ("devig_live", "devig_shadow", "devig"), date)
    detail = ""
    if isinstance(data, dict) and data:
        methods = data.get("methods")
        bits = []
        if data.get("status") or data.get("verdict"):
            bits.append(str(data.get("verdict") or data.get(
                "status")).replace("_", " "))
        if data.get("n_books") is not None:
            bits.append("bookmaker count %s" % data["n_books"])
        if isinstance(methods, dict):
            for name in sorted(methods):
                m = methods[name]
                if isinstance(m, dict):
                    bits.append("%s slope %s, Brier %s" % (
                        name, _p0_fmt(m.get("slope"), 3),
                        _p0_fmt(m.get("brier"), 4)))
        detail = (" Recorded comparison result, from %s: %s."
                  % (esc(fname), esc("; ".join(bits) or "recorded")))
    elif isinstance(data, list) and data:
        counts = Counter(str(r.get("method") or "unknown")
                         for r in data if isinstance(r, dict))
        live_recs = sum(1 for r in data if isinstance(r, dict)
                        and r.get("decides"))
        detail = (" Records (%s): %d records, methods %s, %d marked "
                  "live and deciding." % (
                      esc(fname), len(data),
                      esc(_plain_recorded(dict(counts))),
                      live_recs))
    elif corrupt:
        detail = " " + _p0_unavailable(
            "Margin removal comparison result",
                                       corrupt=corrupt)
    else:
        detail = (" No margin removal result file is in the "
                  "run folder yet.")
    live_methods = Counter(
        str(v.get("devig_method_live")) for v in verdicts or []
        if isinstance(v, dict) and v.get("devig_method_live"))
    if live_methods:
        live_txt = ("Shin for three outcome books, power otherwise, live; "
                    "methods on shipped picks %s"
                    % _plain_recorded(dict(live_methods)))
    else:
        live_name = ("Shin for three outcome books, power otherwise"
                     if "shin" in str(live or "").lower()
                     else (live or "power"))
        live_txt = ("%s, the earlier live method, with no "
                    "bookmaker margin removal repricing recorded "
                    "on this board" % live_name)
    return ("<h3>Bookmaker margin removal method</h3>"
            "<p>Live method: <b>%s</b>. Edge basis on this "
            "board: %s. Comparison methods recorded only: %s, "
            "against power and proportional, the earlier "
            "method.%s</p>"
            % (esc(live_txt),
               esc(_plain_recorded(dict(basis)) if basis
                   else "none"),
               esc(shadow_method or "Shin for three outcome books, "
                                     "power as fallback, power "
                                     "otherwise"),
               detail))


def _p0_harm_html(run_dir, date):
    fname, data, corrupt = _p0_find(
        run_dir, ("goals_rich_harm", "harm_monitor", "harm"), date)
    if not isinstance(data, dict) or not data:
        data = _p0_live_report(run_dir, date).get("harm_monitor")
        if isinstance(data, dict) and data:
            fname = "p0_live_report.json"
    if not isinstance(data, dict) or not data:
        mod = _p0_import("goals_rich_harm_monitor")
        prereg = getattr(mod, "PREREG", {}) if mod else {}
        cats = ", ".join(
            str(c).replace("_", " ")
            for c in (prereg.get("categories") or
                      ["three_odds", "goal_rush"])) \
            if isinstance(prereg, dict) else "three odds, goal rush"
        return ("<h3>Goal rich harm status</h3>" + _p0_unavailable(
            "Harm monitor result", "goals_rich_harm", corrupt,
            "The status is therefore not enough evidence, or "
            "not yet run, and must never be read as safe. The "
            "monitor covers %s, pooled in pairs with and "
            "without the change, using a confidence sequence "
            "that stays valid at every look. It flags harm "
            "on the same day and never flips the kill switch "
            "itself." % cats))
    primary = data.get("primary_pooled") or {}
    status = str(data.get("status") or primary.get("status")
                 or "not recorded")
    cls = "warn" if status == "HARM" else "note"
    by_cat = data.get("by_category") or {}
    cat_txt = "; ".join(
        "%s: %s, count %s" % (
            c.replace("_", " "),
            str((by_cat[c] or {}).get(
                "status", "not recorded")).lower(),
            (by_cat[c] or {}).get("n", "not recorded"))
        for c in sorted(by_cat) if isinstance(by_cat[c], dict))
    status_text = {"HARM": "harm found"}.get(
        status, status.lower())
    return ("<h3>Goal rich harm status</h3>"
            "<p class='%s'><b>%s</b>, from %s: pooled count %s, "
            "mean paired difference %s per unit, confidence "
            "sequence [%s, %s], scored days %s, kill switch "
            "currently %s.%s %s</p>"
            % (cls, esc(status_text), esc(fname),
               esc(primary.get("n", "not recorded")),
               _p0_fmt(primary.get("mean_diff_per_unit"), 4),
               _p0_fmt(primary.get("cs_lo"), 4),
               _p0_fmt(primary.get("cs_hi"), 4),
               esc(data.get("scored_days", "not recorded")),
               esc(data.get("kill_switch_current", "not recorded")),
               (" " + esc(cat_txt) + ".") if cat_txt else "",
               esc(data.get("recommendation") or "")))


def _p0_ledger_html(run_dir, date):
    fname, data, corrupt = _p0_find(
        run_dir, ("bundle_ledger", "daily_bundle_ledger", "ledger"),
        date)
    entries = []
    if isinstance(data, list):
        entries = [e for e in data if isinstance(e, dict)]
    elif isinstance(data, dict) and data:
        if isinstance(data.get("entries"), list):
            entries = [e for e in data["entries"] if isinstance(e, dict)]
        elif data.get("entry_hash") or data.get("bundle_hash"):
            entries = [data]
        elif isinstance(data.get("last_entry"), dict):
            entries = [data["last_entry"]]
    if not entries:
        bundle = _p0_live_report(run_dir, date).get("bundle_ledger")
        if isinstance(bundle, dict) and isinstance(
                bundle.get("entry"), dict):
            entries = [bundle["entry"]]
            fname = "p0_live_report.json"
    if entries:
        last = entries[-1]
        chain = ""
        mod = _p0_import("daily_bundle_ledger")
        if mod is not None and len(entries) > 1:
            try:
                problems = mod.verify_chain(entries)
                chain = (" Chain check: %s."
                         % ("intact (%d entries)" % len(entries)
                            if not problems
                            else "broken: " + "; ".join(problems[:3])))
            except Exception:
                chain = " Chain check could not run."
        return ("<h3>Daily bundle ledger hash</h3><p>Ledger (%s): "
                "date %s, bundle hash <code>%s</code>, entry hash "
                "<code>%s</code>, previous <code>%s</code>, committed "
                "%s, algorithm %s.%s</p>"
                % (esc(fname), esc(last.get("date") or "not recorded"),
                   esc(last.get("bundle_hash") or "not recorded"),
                   esc(last.get("entry_hash") or "not recorded"),
                   esc(last.get("prev_hash") or "not recorded"),
                   esc(last.get("committed_at") or "not recorded"),
                   esc(last.get("algorithm") or "not recorded"),
                   esc(chain)))
    # No ledger entry yet: publish the board fingerprint (hash of the
    # verdicts/slips bytes in this folder) clearly labelled as NOT a
    # ledger commitment, so today still has a checkable hash.
    fp = []
    for name in ("verdicts.json", "slips.json"):
        path = os.path.join(run_dir or "", name)
        if os.path.exists(path):
            try:
                with open(path, "rb") as f:
                    fp.append("%s sha256 <code>%s</code>"
                              % (name, hashlib.sha256(f.read()).hexdigest()))
            except OSError:
                pass
    fp_txt = (" Board fingerprint for checking (not a ledger "
              "commitment): " + "; ".join(fp) + ".") if fp else ""
    return ("<h3>Daily bundle ledger hash</h3>" + _p0_unavailable(
        "Ledger entry", "bundle_ledger", corrupt,
        "No hash-chained commitment has been recorded for this board "
        "yet, so no ledger hash is claimed." + fp_txt))


def _p0_candidate_html(run_dir, date, verdicts, events):
    fname, data, corrupt = _p0_find(
        run_dir, ("candidate_coverage", "candidate_log",
                  "candidate_ledger"), date)
    if isinstance(data, (dict, list)) and data:
        if isinstance(data, list):
            data = {"rows": len(data)}
        labels = {
            "fixtures": "fixtures", "offered": "offered",
            "offered_rows": "offered rows",
            "priced_rows": "priced rows",
            "priced_share_of_offered": "priced share of offered",
            "selected_rows": "selected rows",
            "offered_count": "offered count",
            "logged": "logged", "logged_count": "logged count",
            "rows": "rows", "row_count": "row count",
            "candidates": "candidates", "coverage": "coverage",
            "coverage_share": "coverage share", "share": "share",
            "contradictions": "contradictions",
            "status": "status", "verdict": "verdict"}
        bits = []
        for key, label in labels.items():
            if data.get(key) is not None:
                val = data[key]
                if isinstance(val, list):
                    val = "%d (%s)" % (len(val), "; ".join(
                        str(x) for x in val[:3]))
                elif isinstance(val, str):
                    val = val.replace("_", " ")
                bits.append("%s %s" % (label, val))
        return ("<h3>Candidate coverage</h3><p>Candidate log, "
                "from %s: %s. The denominator is every offered "
                "fixture, market and line. Anything not logged "
                "is a gap, not a zero.</p>"
                % (esc(fname), esc("; ".join(bits) or "recorded")))
    log_dir = os.path.join(run_dir or "", "candidate_log")
    if os.path.isdir(log_dir):
        try:
            logs = sorted(n for n in os.listdir(log_dir)
                          if n.startswith("candidate_log_"))
        except OSError:
            logs = []
        if logs:
            return ("<h3>Candidate coverage</h3><p>Candidate log "
                    "written: %s (full offered log, rolling; priced "
                    "rows in the permanent candidate table). Offered "
                    "/ priced / selected counts are in the edge "
                    "distribution block in Board honesty above.</p>"
                    % esc(", ".join(logs)))
    # Fall back to the coverage ledger already computed from the
    # board itself (market_coverage), labelled as board-derived.
    if market_coverage is not None and verdicts:
        try:
            ev_by_id = {e["eventId"]: e for e in events or []
                        if isinstance(e, dict) and e.get("eventId")}
            fixtures = []
            for v in verdicts:
                if not isinstance(v, dict):
                    continue
                ev = ev_by_id.get(v.get("eventId")) or {}
                markets = (ev.get("odds") or {}).get("markets") or []
                fixtures.append({
                    "markets_offered": [m.get("name") for m in markets
                                        if isinstance(m, dict)
                                        and m.get("status") == 0],
                    "evaluated_families": v.get("evaluated_families") or {},
                    "selected_family": (v.get("market_family")
                                        if v.get("verdict") == "SELECTION"
                                        else None)})
            board = market_coverage.board_coverage(fixtures)
            fams = board.get("families") or {}
            offered = sum(r.get("offered", 0) for r in fams.values())
            priced = sum(r.get("priced", 0) for r in fams.values())
            cand = sum(r.get("candidate", 0) for r in fams.values())
            contra = board.get("contradictions") or []
            return ("<h3>Candidate coverage</h3><p>No candidate-log "
                    "result file yet; board-derived coverage ledger: "
                    "%s fixtures, median %s markets offered, family "
                    "funnel offered %d &rarr; priced %d &rarr; "
                    "candidate %d (fixture-family counts), "
                    "contradictions %d%s. Full per-family table is in "
                    "Market pricing coverage above.</p>"
                    % (esc(board.get("fixtures", len(fixtures))),
                       esc(board.get("median_markets_offered",
                                     "not recorded")),
                       offered, priced, cand, len(contra),
                       (" — " + esc("; ".join(contra[:3])))
                       if contra else ""))
        except Exception as exc:
            return ("<h3>Candidate coverage</h3><p class='note'>"
                    "Candidate coverage unavailable: %s</p>"
                    % esc(str(exc)))
    return ("<h3>Candidate coverage</h3>" + _p0_unavailable(
        "Candidate coverage", "candidate_coverage", corrupt))


def p0_live_section(verdicts, events=None, run_dir=None, date=None):
    """P0 live claims/info/edge section (rendering only, fail-open)."""
    run_dir = run_dir or BASE
    blocks = []
    for fn, args in ((_p0_claims_html, (run_dir, date)),
                     (_p0_info_html, (run_dir, date)),
                     (_p0_edge_html, (verdicts,)),
                     (_p0_devig_html, (run_dir, date, verdicts)),
                     (_p0_harm_html, (run_dir, date)),
                     (_p0_ledger_html, (run_dir, date)),
                     (_p0_candidate_html, (run_dir, date, verdicts,
                                           events))):
        try:
            blocks.append(fn(*args))
        except Exception as exc:  # one block must not kill the board
            blocks.append("<p class='note'>%s unavailable: %s</p>"
                          % (esc(fn.__name__), esc(str(exc))))
    return ("<h2 id='p0-live'>Claims, information test and edge "
            "honesty, live</h2>\n"
            "<p class='sub'>What this board may and may not claim, "
            "with the evidence bar for each claim. Shadow/record-only "
            "items decide nothing and are labelled as such.</p>\n"
            + "\n".join(blocks))


def p1_shadow_section(run_dir=None, date=None):
    """P1 calibration sample-size footnote + shadow counts (fail-open).

    Decision (14 Dec 2026): sample size prints as this board footnote,
    not per-pick -- verdict family names do not map 1:1 onto settled
    sample families and confidence renders at many sites, so a per-pick
    n could misstate the evidence behind that pick."""
    run_dir = run_dir or BASE
    path = os.path.join(run_dir, "p1_shadow_report.json")
    if not os.path.exists(path):
        return ""
    try:
        with open(path, encoding="utf-8") as fh:
            rep = json.load(fh)
    except Exception:
        return ""
    cal = (rep.get("slices") or {}).get("calibration_ladder") or {}
    rows = "".join(
        "<tr><td>%s</td><td class='num'>%s</td><td>%s</td>"
        "<td class='num'>%s</td></tr>"
        % (esc(str(fam).replace("_", " ")), rec.get("n"),
           esc(str(rec.get("rung") or "").replace("_", " ")),
           rec.get("to_300"))
        for fam, rec in sorted((cal.get("families") or {}).items()))
    blend = cal.get("learned_blend_weight") or {}
    slices = rep.get("slices") or {}
    slice_names = {
        "nb_corners": "negative binomial corners",
        "calibration_ladder": "calibration ladder"}
    counts = "; ".join(
        "%s %s fixtures" % (
            slice_names.get(
                name, str(name).replace("_", " ")),
            rec.get("fixtures_recorded"))
        for name, rec in sorted(slices.items())
        if isinstance(rec, dict) and rec.get("fixtures_recorded") is not None)
    return (
        "<h2 id='p1-shadows'>Calibration sample size and audit slices</h2>\n"
        "<p class='sub'>Confidence on this board is agent judgement "
        "discounted by the interim band map, not a fitted model. Settled "
        "sample behind calibration: <b>%s picks over %s days</b> "
        "(information test). Learned blend weight compared with "
        "the market price: <b>%s</b>, recorded and not applied, "
        "so no edge is claimed while it is 0. Lower bound "
        "ranking, calibration ladder, joint honesty, expected "
        "goals fallback buckets and ledger verification run "
        "live in the next section. The negative binomial "
        "corners model and Dixon-Coles probability spaces are "
        "recorded beside this board: %s. The corners flag "
        "stays off.</p>\n"
        % (cal.get("n_primary"), cal.get("days_primary"),
           blend.get("w_hat"), esc(counts))
        + ("<table><tr><th>Family</th><th>Settled picks</th>"
           "<th>Calibration rung</th>"
           "<th>Picks still needed to reach 300</th></tr>"
           "%s</table>\n"
           % rows if rows else ""))


def _plain_recorded(value):
    """One recorded mapping as plain labelled pairs.

    Recorded dictionaries printed as raw dictionary text put
    field names, quotes and braces in front of the reader.
    Keys print with spaces instead of underscores and nested
    mappings flatten one level into the same sentence.
    """
    if isinstance(value, dict):
        parts = []
        for key in sorted(value, key=str):
            item = value[key]
            label = str(key).replace("_", " ")
            if label == "xg":
                label = "expected goals"
            if isinstance(item, dict):
                inner = "; ".join(
                    "%s %s" % (str(k).replace("_", " "),
                               str(v).replace("_", " "))
                    for k, v in sorted(item.items(), key=str))
                parts.append("%s: %s" % (label, inner))
            else:
                parts.append("%s %s" % (
                    label, str(item).replace("_", " ")))
        return "; ".join(parts) or "none recorded"
    if value is None:
        return "none recorded"
    return str(value).replace("_", " ")


def audit_live_section(run_dir=None, date=None):
    """Audit shadow->live section (14 Dec 2026, fail-open).

    Prints what now runs live in the driver/selection path and what
    stays evidence-gated, from audit_live_report.json plus the news
    ablation and delta readings sidecars when present. Numbers come
    from those files only; absent files print nothing."""
    run_dir = run_dir or BASE
    path = os.path.join(run_dir, "audit_live_report.json")
    if not os.path.exists(path):
        return ""
    try:
        with open(path, encoding="utf-8") as fh:
            rep = json.load(fh)
    except Exception:
        return ""
    if rep.get("killed"):
        return ("<h2 id='audit-live'>Audit slices live wiring</h2>\n"
                "<p class='sub'>Killed by %s — pre-live ranking and "
                "printing restored.</p>\n" % esc(rep["killed"]))
    lb = rep.get("lower_bound") or {}
    ledger = rep.get("ledger") or {}
    claims = rep.get("claims") or {}
    rows = "".join(
        "<tr><td>%s</td><td>%s</td></tr>" % (
            esc(str(k).replace("_", " ")),
            esc(_plain_recorded(v)
                if isinstance(v, dict)
                else str(v).replace("_", " ")))
        for k, v in sorted((rep.get("items") or {}).items()))
    extra = []
    for fname, label, keys in (
            ("news_ablation_shadow.json", "News ablation",
             ("selections_scored", "rank_changed", "pick_changed")),
            ("delta_readings_shadow.json", "Delta readings", ())):
        fpath = os.path.join(run_dir, fname)
        if not os.path.exists(fpath):
            continue
        try:
            with open(fpath, encoding="utf-8") as fh:
                doc = json.load(fh)
        except Exception:
            continue
        if keys:
            key_names = {
                "selections_scored": "selections scored",
                "rank_changed": "rank changed count",
                "pick_changed": "pick changed count"}
            extra.append(
                "%s: %s. The decision waits for the added "
                "information confidence interval to exclude "
                "zero." % (label, ", ".join(
                    "%s %s" % (key_names.get(k, k), doc.get(k))
                    for k in keys)))
        else:
            draw = doc.get("draw_prior_diagnostic") or {}
            clv = doc.get("clv_hierarchy") or {}
            ident = doc.get("identity_precision_recall") or {}
            extra.append(
                "%s: draw count %s, log loss gain %s natural "
                "log units, and the held out requirement is "
                "not met. Closing line value order coverage is "
                "%s and identity is %s, with the decision held "
                "by the standing rule." % (
                    label, draw.get("n"), draw.get("logloss_gain_nats"),
                    clv.get("hierarchy_coverage"), ident.get("status")))
    direction = rep.get("direction_caps") or {}
    shrink = rep.get("calibration_shrink") or {}
    if direction or shrink:
        extra.append(
            "direction limits: opposite favourite %s of %s "
            "classifiable, plus line %s selections, with limits "
            "of 50 percent opposite, 35 percent plus line and "
            "35 percent per family, printed and enforced on "
            "each slip. Calibration shrinking: %s selections "
            "stamped, learned engine weight %s from %s picks "
            "over %s days. The printed claim is shrunk toward "
            "the market price after the bookmaker margin was "
            "removed, no confidence above the market is "
            "claimed while the learned engine weight "
            "confidence interval includes zero, and the rung "
            "and family count print on each selection"
            % (direction.get("opposite"),
               direction.get("classifiable"),
               direction.get("plus_line"), shrink.get("stamped"),
               shrink.get("w_hat"), shrink.get("n_primary"),
               shrink.get("days_primary")))
    # Item 10/11 + Slice F BLOCK fix: printed claims state comes
    # from the audit report, never hardcoded; only exactly True
    # counts, absent fields fail closed, scope is printed, and a
    # corners flag ON without its proof bar reads not promoted.
    claims_text = (
        "promotion bars clear (%s scope only)"
        % esc(claims.get("edge_claim_scope") or "overall")
        if claims.get("edge_claim_allowed") is True
        else "<b>no forecasting-edge claim</b>")
    corners_text = (
        "on and promoted" if claims.get("corners_flag_on") is True
        and claims.get("corners_promoted") is True
        else "on and not promoted, because the proof "
             "requirement is not met"
        if claims.get("corners_flag_on") is True else "off")
    apwin_text = ("promoted" if claims.get("apwin_promoted") is True
                  else "unpromoted until its bars clear")
    return (
        "<h2 id='audit-live'>Audit slices — live wiring, gated claims</h2>\n"
        "<p class='sub'>The cautious value margin is a live ranking input "
        "(stamped on %s selections, mean cautious value margin %s, "
        "negative share %s, cautious value margin best agrees with "
        "the shipped pick %s). Calibration ladder "
        "rungs applied as identity until the fitted-map bar clears: "
        "%s. Expected goals buckets: %s. Bundle ledger: %s (%s entries, "
        "record identity %s). "
        "Learned blend weight %s, not applied: %s; corners "
        "flag %s, APWin %s.%s</p>\n"
        % (lb.get("stamped"), lb.get("mean_lb_ev"),
           lb.get("negative_lb_ev_share"),
           esc(lb.get("lb_best_agrees_with_pick") or ""),
           esc(_plain_recorded(rep.get("calibration_rungs"))),
           esc(_plain_recorded(rep.get("xg_buckets"))),
           esc(str(ledger.get("status") or "").replace("_", " ")),
           ledger.get("entries"),
           esc(str(ledger.get("head_hash") or "")[:12]),
           claims.get("w_hat"), claims_text, corners_text, apwin_text,
           (" " + esc("; ".join(extra)) + ".") if extra else "")
        + ("<table><tr><th>Slice</th><th>Live / gated</th></tr>%s"
           "</table>\n" % rows if rows else ""))


def run_checklist_closeout(run_dir, delivered_evidence,
                           booking_name=None):
    """F-351 close-out hook: re-run the checklist after a report
    rebuild + delivery, so rep-build reflects the rebuilt report
    and the delivery PENDINGs close (12 Dec: rep-build FAIL and
    two PENDINGs stayed stale after the fix shipped)."""
    import subprocess
    cmd = [sys.executable,
           os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "run_checklist.py"),
           run_dir, "--closeout", "--delivered", delivered_evidence]
    if booking_name and os.path.exists(
            os.path.join(run_dir, booking_name)):
        cmd += ["--booking", booking_name]
    return subprocess.run(cmd).returncode


def _release_gate_booking_time():
    """The clock the release gate is judged at.

    The regeneration driver states its regeneration time in the
    GOAT_REGEN_TIME_WAT environment value for every step it runs,
    and the board gate already judges kickoff against that stated
    time. The release gate must use the same stated time. Judging
    a replayed board against the wall clock marked every card as
    already started, which exempted every selection from the
    audit completeness check and let a stale board render instead
    of being withheld. A live regeneration states the current
    time, and a build with no stated time uses the wall clock, so
    live behaviour is unchanged. A malformed stated time fails
    loudly, because a silent fall back to the wall clock is the
    defect itself.
    """
    stated = os.environ.get("GOAT_REGEN_TIME_WAT")
    if stated:
        parsed = datetime.fromisoformat(str(stated))
        if parsed.tzinfo is None:
            from datetime import timedelta
            parsed = parsed.replace(
                tzinfo=timezone(timedelta(hours=1)))  # WAT
        return parsed.isoformat()
    return datetime.now(timezone.utc).isoformat()


def _slips_envelope_flags(verdicts_data, now=None,
                          generation_id=None,
                          generation_conflict=None):
    """Top level slips stamps carried from the verdicts envelope.

    A slips rebuild from promoted finals must keep the Arbiter
    promoted flag, its promotion time and source, and the pool
    name, with a true generated time for this rebuild. The
    24 December 2026 rebuild dropped the flag and stamped the
    pre-promotion analysis time, so the slips file read as an
    unpromoted board generated before promotion happened. An
    unpromoted envelope keeps the exact old shape: the verdicts
    generated time and no promoted stamps invented.
    """
    data = verdicts_data if isinstance(verdicts_data, dict) else {}
    conflict = generation_conflict or data.get("generation_conflict")
    if data.get("arbiter_promoted") is not True:
        flags = {"generated_at": (
            data.get("generated_at_utc")
            or datetime.now(timezone.utc).isoformat())}
        if conflict:
            flags["generation_conflict"] = conflict
            return flags
        effective = generation_id or data.get("generation_id")
        if effective:
            flags["generation_id"] = effective
        return flags
    moment = now or datetime.now(timezone.utc)
    flags = {
        "generated_at": moment.isoformat(),
        "arbiter_promoted": True,
        "pool": "arbiter_final_picks_only",
    }
    if conflict:
        flags["generation_conflict"] = conflict
    else:
        effective = generation_id or data.get("generation_id")
        if effective:
            flags["generation_id"] = effective
    if data.get("arbiter_promoted_at_wat"):
        flags["arbiter_promoted_at_wat"] = data[
            "arbiter_promoted_at_wat"]
    if data.get("arbiter_source"):
        flags["arbiter_source"] = data["arbiter_source"]
    return flags


def _strict_run_json(name):
    """Read one run artefact strictly.

    Returns (value, error, exists). A corrupt artefact is an
    error, never an absent one.
    """
    path = os.path.join(BASE, name)
    if not os.path.exists(path):
        return None, None, False
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh), None, True
    except (json.JSONDecodeError, OSError, ValueError) as exc:
        return None, "%s exists but cannot be read (%s)" % (
            name, type(exc).__name__), True


def _aimode_gate_inputs(verdicts_sorted, slips):
    """AI Mode census inputs for the release gate, fail closed.

    The gate judges the same summary, backfilled events and
    per-unit records the board claims. A backfill artefact or
    stamp with no readable summary, and a summary with no census
    fields, are gate failures. A legacy board with no backfill
    artefact or stamp claims no consumption and is not failed
    for absence alone.
    """
    summary, summary_error, summary_exists = _strict_run_json(
        "google_ai_mode.json")
    events, events_error, events_exists = _strict_run_json(
        "events_backfilled.json")
    if not events_exists:
        events, events_error, events_exists = _strict_run_json(
            "events.json")
    if isinstance(events, dict):
        events = events.get("events") or events.get("fixtures") or []
    if events is not None and not isinstance(events, list):
        events_error = "backfilled events artefact is not a list"
        events = []
    records = None
    if isinstance(slips, dict):
        records = slips.get("aimode_consumption_records")
    if records is None and isinstance(summary, dict):
        records = summary.get("consumption_records")
    stamped = bool(records)
    for row in list(verdicts_sorted or []) + list(events or []):
        if isinstance(row, dict) and row.get("backfill_fields"):
            stamped = True
            break
    claimed = bool(summary_exists or stamped or (
        events_exists and os.path.exists(
            os.path.join(BASE, "events_backfilled.json"))))
    errors = [e for e in (summary_error, events_error) if e]
    if claimed and not summary_exists:
        errors.append(
            "backfill artefacts or stamps claim AI Mode ran but "
            "google_ai_mode.json is absent, so consumption "
            "cannot be proved")
    if summary_exists and not summary_error:
        if not isinstance(summary, dict):
            errors.append("google_ai_mode.json is not an object")
            summary = None
        elif claimed and not any(
                summary.get(key) for key in (
                    "consumption_records", "records", "census",
                    "xg", "stats", "shared", "consumed")):
            errors.append(
                "google_ai_mode.json claims backfill ran but "
                "carries no census fields or consumption records")
    inputs = {
        "events": events or [],
        "aimode_consumption_records": records,
        "google_ai_mode": summary,
        "aimode_summary": summary,
    }
    if errors:
        inputs["aimode_summary_error"] = "; ".join(errors)
    return inputs


def _write_oracle_native_held_artefact(verdicts_sorted,
                                       generation_id=None,
                                       events=None, now_ts=None):
    """Generation caller for native Oracle categories.

    Writes oracle_native_categories.json beside slips.json on
    every board build, stamped with the exact board generation.
    The population is the imported Oracle native chosen
    population: the same frozen bucket the Arbiter read
    (events plus verdicts) runs through oracle_native_chosen,
    and categories build from chosen, analysed legs and
    nonsenior chosen verbatim. Booking stays off here; the
    booking caller owns journal and reload proof.

    Only when the native producer cannot run does the artefact
    fall back to the held mapped-Arbiter population, with the
    producer failure named on the artefact so mapped rows are
    never dressed as native and decision A7 still holds them.
    """
    import oracle_native_slips
    artefact = None
    if events:
        try:
            import time as _time
            import arbiter_producers
            import oracle_native_chosen
            # Skip and name fixtures with no usable raw
            # markets, 2 Jan 2027: one kicked off data void
            # fixture otherwise kills the whole native
            # population and every native row falls back held.
            usable_events, skipped = \
                arbiter_producers.usable_bucket_events(events)
            packet = arbiter_producers.build_bucket(
                usable_events, verdicts_sorted,
                generation_id or "oracle-native-artefact")
            population = oracle_native_chosen.produce(
                packet["fixtures"],
                _time.time() if now_ts is None else now_ts)
            artefact = oracle_native_chosen.build_artefact(
                population, generation_id=generation_id)
            if skipped:
                artefact["native_skipped_fixtures"] = skipped
        except Exception as exc:  # noqa: BLE001 - named fallback
            artefact = oracle_native_slips.build_held_artefact(
                verdicts_sorted, generation_id=generation_id)
            # Exception text can carry paths, payload fragments
            # or credential material. The artefact names the
            # class and a fixed reason only.
            artefact["native_producer_error"] = (
                "%s: native producer failed; detail in local "
                "logs only" % type(exc).__name__)
            artefact["status"] = (
                "native producer failed, held mapped artefact; "
                "mapped rows print only under decision A7")
    if artefact is None:
        artefact = oracle_native_slips.build_held_artefact(
            verdicts_sorted, generation_id=generation_id)
        artefact["native_producer_error"] = (
            "events absent at board generation; native chosen "
            "population not produced")
    path = os.path.join(BASE, "oracle_native_categories.json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(artefact, fh, indent=2)
    os.replace(tmp, path)
    return path


def _native_entries_for_emit(verdicts_sorted,
                             generation_id=None, events=None):
    """Projected native entries for the 63 row emit.

    The producer builds the native artefact before the
    promotion decision and stamps it with the promoted
    generation, 2 Jan 2027. When that artefact is already
    in the run folder for this generation, reuse it exactly
    so the report emit, the promotion gate and the booking
    caller all judge one native population. Otherwise build
    it here through the same writer. A held mapped artefact
    claims nothing: its entries return as named exceptions
    with the producer failure named, never dressed as
    native claims.
    """
    import oracle_native_slips
    path = os.path.join(BASE, "oracle_native_categories.json")
    artefact = None
    # Content binding, 2 Jan 2027 security review: the
    # stamps inside the artefact are copyable plain
    # text, so reuse also requires the categories hash
    # the producer recorded in slips.json at promotion.
    # A swapped artefact rebuilds instead of claiming.
    _recorded_hash = None
    try:
        with open(os.path.join(BASE, "slips.json"),
                  encoding="utf-8") as fh:
            _slips_doc = json.load(fh)
        if isinstance(_slips_doc, dict):
            _recorded_hash = _slips_doc.get(
                "native_artefact_sha256")
    except (OSError, ValueError):
        _recorded_hash = None
    try:
        with open(path, encoding="utf-8") as fh:
            existing = json.load(fh)
        if isinstance(existing, dict) \
                and existing.get("schema") == \
                "oracle-native-categories-v1" \
                and existing.get("population_provenance") == \
                oracle_native_slips.NATIVE_CHANCE_PROVENANCE \
                and generation_id \
                and existing.get("generation_id") == generation_id \
                and isinstance(existing.get("categories"),
                               list) \
                and _recorded_hash \
                and _recorded_hash == \
                oracle_native_slips.native_artefact_hash(
                    existing.get("categories")):
            artefact = existing
    except (OSError, ValueError):
        artefact = None
    if artefact is None:
        _write_oracle_native_held_artefact(
            verdicts_sorted, generation_id=generation_id,
            events=events)
        try:
            with open(path, encoding="utf-8") as fh:
                artefact = json.load(fh)
        except (OSError, ValueError):
            return []
    if not isinstance(artefact, dict):
        return []
    _categories = artefact.get("categories")
    projected = oracle_native_slips.project_native_entries(
        _categories if isinstance(_categories, list) else [])
    if artefact.get("schema") != "oracle-native-categories-v1" \
            or artefact.get("population_provenance") != \
            oracle_native_slips.NATIVE_CHANCE_PROVENANCE:
        reason = artefact.get("native_producer_error") or (
            "native population held; mapped rows claim no "
            "coverage")
        for entry in projected:
            entry["state"] = "named_exception"
            entry["named_exception"] = True
            entry["status"] = "named_exception"
            entry["reason"] = reason
            entry["booking_eligible"] = False
    return projected


def _run_release_gate(verdicts_sorted, slips, arbiter_promoted=None,
                      board_type="main", use_existing_slips=False,
                      generation_id=None, generation_conflict=None):
    """Slice D release gate, fail closed (19 Dec 2026 wiring).

    Runs on the full render path only, before slips.json is
    rewritten and before report.html renders. On failure it
    writes withheld_release_gate.txt, leaves slips.json bytes
    untouched and raises SystemExit naming the failed checks, so
    the caller exit is nonzero and the booker must key off that
    exit and the withheld file, never off slips.json presence
    (a stale slips.json may sit in the folder). On pass it clears
    a withheld file left by an earlier failed run, so a fixed
    rerun is not blocked forever. release_gate.json is written
    either way: the artefact the gate judged."""
    _gate_cfg = release_gates.load_config()
    _booking_time = _release_gate_booking_time()
    for _card in verdicts_sorted:
        if isinstance(_card, dict):
            _card["card_label"] = board_presentation.pick_label(
                _card, _booking_time)
    # Board type authority: on the existing-slips path the
    # gated document carries its own type and frozen gate
    # record. The command line flag must agree with it, or a
    # remaining-fixtures board draws false macro alarms and a
    # main board evades judgement. Mismatch withholds by name.
    if use_existing_slips:
        try:
            with open(os.path.join(BASE, "slips.json"),
                      encoding="utf-8") as _fh:
                _doc = json.load(_fh)
        except (OSError, ValueError):
            _doc = {}
        _doc_type = _doc.get("board_type") or (
            _doc.get("empty_majority_gate") or {}).get("board_type")
        if _doc_type and _doc_type != board_type:
            with open(os.path.join(BASE,
                                   "withheld_release_gate.txt"),
                      "w", encoding="utf-8") as _fh:
                _fh.write(
                    "WITHHELD\nboard type mismatch: gated "
                    "slips document is %r but the render flag "
                    "says %r; rerun with the document board "
                    "type\n" % (_doc_type, board_type))
            raise SystemExit(
                "release gate failed, board withheld: board "
                "type mismatch, document %r against flag %r"
                % (_doc_type, board_type))
        if _doc_type:
            board_type = _doc_type
    _board = {"cards": verdicts_sorted, "slips": slips,
              "booking_time": _booking_time,
              "board_type": board_type}
    # Macro floors judge markets scored from a census computed
    # fresh here from this board verdicts, never from a prior
    # pass file bound only by fixture count. A census that
    # cannot compute reads unproven by name in the macro
    # record, never a guessed share.
    try:
        import scored_share as _scored_share
        _board["scored_share"] = \
            _scored_share.compute_scored_share(
                BASE, verdicts=verdicts_sorted)
    except Exception:  # noqa: BLE001 -- macro reads unproven
        pass
    _board.update(_aimode_gate_inputs(verdicts_sorted, slips))
    if arbiter_promoted is not None:
        # The envelope flag from verdicts.json. Absent means the
        # producer stage never promoted this board, and the gate
        # withholds instead of shipping pre-Arbiter picks.
        _board["arbiter_promoted"] = bool(arbiter_promoted)
    _gate = release_gates.release_gate(_board, cfg=_gate_cfg)
    if generation_conflict:
        _gate["passed"] = False
        _gate["withheld"] = True
        _gate.setdefault("checks", {})["generation_identity"] = {
            "passed": False, "failures": [generation_conflict]}
        _gate["generation_conflict"] = generation_conflict
    elif generation_id:
        _gate["generation_id"] = generation_id
    with open(os.path.join(BASE, "release_gate.json"), "w",
              encoding="utf-8") as _fh:
        json.dump(_gate, _fh, indent=2)
    # Producer stamping phase one (lane 133): record the exact
    # release record this gate produced. The stamp is recorded
    # by main after slips.json is written in this same run,
    # because record_gate_file hashes and fingerprints the
    # judged verdicts and slips artefacts on disk. Stamping
    # here before slips.json exists gave a lawful staged render
    # with no slips file a null judged fingerprint and refused
    # it as if no board had been judged. The gate still writes
    # release_gate.json before report bytes exist, and a
    # refused stamp still withholds by name.
    if not _gate["passed"]:
        with open(os.path.join(BASE, "withheld_release_gate.txt"),
                  "w", encoding="utf-8") as _fh:
            _fh.write((_gate.get("withheld_page") or "WITHHELD")
                      + "\n")
        raise SystemExit(
            "release gate failed, board withheld: "
            + ", ".join(name for name, check
                        in _gate["checks"].items()
                        if not check["passed"]))
    _stale = os.path.join(BASE, "withheld_release_gate.txt")
    if os.path.exists(_stale):
        os.remove(_stale)
    # Stamp the gate macro record, markets floor included,
    # into the slips census the checklist reads. Without this
    # the checklist macro surface could print PASS with the
    # markets floor unproven, because the slip-builder census
    # runs before the scored-share census exists.
    global LAST_FUNNEL_CENSUS
    _macro = ((_gate.get("diagnostics") or {})
              .get("funnel_census") or {}).get("macro_floors")
    if isinstance(LAST_FUNNEL_CENSUS, dict) and _macro:
        LAST_FUNNEL_CENSUS = dict(LAST_FUNNEL_CENSUS)
        LAST_FUNNEL_CENSUS["macro_floors"] = _macro
    return _gate


def _record_release_producer_stamp(base, generation_id,
                                   release_gate_result):
    """Record the release gate's phase one stamp after slips exist.

    record_gate_file binds the release record to the judged
    verdict and slip artefacts it reads from the run folder. A
    full staged render has no slips.json until main writes the
    rebuilt slips in this same run, so stamping at gate time
    read a missing slips file and produced a null judged
    fingerprint. The lawful path stamps here after the write
    and after binding, where the fingerprint and artefact
    hashes are recomputed from the real final board and the
    record content hash covers its final board fingerprint.
    Absent or malformed artefacts still refuse by name. A
    mocked release gate that wrote no record file is left
    unstamped for the agreement assessor to refuse.
    """
    if not isinstance(release_gate_result, dict):
        return None
    path = os.path.join(base, "release_gate.json")
    if not os.path.exists(path):
        return None
    try:
        import generation_producers as _generation_producers
        _stamp = _generation_producers.record_gate_file(
            "release", path, base, generation_id=generation_id)
        if _stamp.get("status") == "refused":
            print("build_report: release producer stamp "
                  "refused: %s" % _stamp.get("reason"))
            if generation_id:
                raise SystemExit(
                    "release producer stamp refused, board "
                    "withheld: %s" % _stamp.get("reason"))
        return _stamp
    except SystemExit:
        raise
    except Exception as _stamp_exc:
        print("build_report: release producer stamp failed: %s"
              % _stamp_exc)
        if generation_id:
            raise SystemExit(
                "release producer stamp failed, board "
                "withheld: %s" % _stamp_exc)
        return None


def _bind_governing_records_after_build(
        base, slips_only, release_gate_result):
    """Bind governing records only to a board they judged.

    A slips only rebuild runs no release gate and renders no
    report, so it must bind neither the release record nor
    the Arbiter record to the rebuilt slips. Leaving their
    older fingerprints in place is the safe result, because
    composition then refuses the changed board by name. A
    full build binds the Arbiter record to the final slips.
    It binds the release record only when the release gate
    ran and passed in this same process, so a failed or
    skipped gate can never launder an older release pass
    onto new slips.
    """
    bound = {"release_gate.json": False,
             "arbiter_record.json": False}
    if slips_only:
        return bound
    bound["arbiter_record.json"] = \
        board_generation.bind_record_to_final_board(
            base, "arbiter_record.json")
    if isinstance(release_gate_result, dict) \
            and release_gate_result.get("passed") is True \
            and release_gate_result.get("withheld") is False:
        bound["release_gate.json"] = \
            board_generation.bind_record_to_final_board(
                base, "release_gate.json")
    return bound


def main(argv=None):
    """Build the board report (report.html) and slips.json.

    --slips-only (M4, review 2 Dec 2026): rebuild slips.json from the
    verdicts and exit WITHOUT rendering the report — the slip-build
    step the regen driver and the daily cron run after analyse and
    before the engine self-check, so it reads a slips.json built
    by the new builder on the current verdicts (never the morning's
    stale file). The slip build itself is identical either way
    (build_slips + the same envelope); only the report render is
    skipped.

    --use-existing-slips (7 Dec 2026): render the report from the
    gated slips.json on disk instead of rebuilding it -- see
    _load_gated_slips(). The file is validated (fail closed) and is
    never rewritten by this build, so a hand-gated board survives the
    report render byte-for-byte. Mutually exclusive with --slips-only:
    rebuilding slips.json and rendering from the existing file are
    opposite operations.
    """
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--slips-only", action="store_true",
                      help="rebuild slips.json only; skip the report render")
    mode.add_argument("--use-existing-slips", action="store_true",
                      help="render from the gated slips.json on disk; "
                           "never rebuild or rewrite it")
    ap.add_argument("--checklist-closeout", default=None,
                    metavar="EVIDENCE",
                    help="F-351: after the report rebuild, re-run "
                         "run_checklist.py --closeout with this "
                         "delivery evidence so rep-build / "
                         "rep-deliver / wa-deliver PENDINGs close "
                         "on the rebuilt report, never stale")
    ap.add_argument("--date", default=None,
                    help="expected board date for the hard AI "
                         "Mode enrichment gate")
    ap.add_argument("--generation", default=None,
                    help="expected generation for the hard AI "
                         "Mode enrichment gate")
    ap.add_argument("--board-type",
                    choices=("main", "remaining-fixtures", "early"),
                    default="main",
                    help="declare the board type before slips are "
                         "built; remaining-fixtures is never "
                         "inferred after empty slips are known")
    ap.add_argument("--revised", action="store_true",
                    help="REVISED / FRESH board superseding this "
                         "morning's board: banner + title label "
                         "(filename unchanged); requires --old-code")
    ap.add_argument("--old-code", action="append", default=[],
                    metavar="'Name=CODE'",
                    help="a superseded morning code, repeatable; "
                         "required with --revised; never the "
                         "Feeling Lucky code")
    ap.add_argument("--sharp-closes", default=None,
                    help="F5b: path to a {eventId: sharp_close} JSON "
                         "(sharp_closing.json shape). With it, legs are "
                         "annotated with their sharp edge + the "
                         "report-only flag at slip-build time. Without "
                         "it the feature is inert. An unreadable file "
                         "warns and builds without sharp edges -- the "
                         "sharp tier is an enhancement, never a reason "
                         "to fail the morning.")
    args = ap.parse_args(argv)
    # Gate first, Peter corrected rule 29 Dec 2026:
    # enrichment runs for every acquired fixture, then
    # analysis proceeds with gaps named Not publicly
    # available at weight zero. Unavailable and
    # quarantined never block. Only universe misalignment
    # (absent census, identity or pack coverage mismatch)
    # returns exit 2 and writes no report or slips.
    from aimode_enrichment_owner import hard_gate
    _gate = hard_gate(
        BASE, expected_board_date=args.date,
        expected_generation_id=args.generation)
    if not _gate["ready"]:
        print("WITHHELD: hard AI Mode enrichment gate blocks "
              "board production: %s"
              % "; ".join(_gate["blockers"][:20]))
        return 2
    if _gate.get("gaps"):
        print("AI Mode gaps named, Not publicly available, "
              "weight zero: %s"
              % "; ".join(_gate["gaps"][:20]))
    if args.old_code and not args.revised:
        ap.error("--old-code only makes sense with --revised")
    if args.revised and args.slips_only:
        ap.error("--revised labels the rendered report; it cannot "
                 "combine with --slips-only (no render)")
    _revised_pairs = None
    if args.revised:
        # Lazy import: normal boards never need revised_board.py;
        # --revised without it fails loud, never ships unlabelled.
        try:
            import revised_board as _rb
        except ImportError as exc:
            ap.error("--revised needs revised_board.py beside this "
                     f"script (sync it into the run folder): {exc}")
        try:
            _revised_pairs = _rb.require_old_codes(
                _rb.parse_old_codes(args.old_code))
        except ValueError as exc:
            ap.error(str(exc))
    sharp_closes = None
    if args.sharp_closes:
        try:
            with open(args.sharp_closes, encoding="utf-8") as f:
                sharp_closes = json.load(f)
            if not isinstance(sharp_closes, dict):
                raise ValueError("sharp closes JSON must be an object")
        except (OSError, ValueError) as exc:
            print(f"[build_report] --sharp-closes unreadable "
                  f"({type(exc).__name__}: {exc}) -- building without "
                  f"sharp edges", file=sys.stderr)
            sharp_closes = None
    verdicts_data = load("verdicts.json")
    verdicts = verdicts_data["verdicts"]
    _generation_id = None
    _generation_conflict = None
    try:
        _existing_slips_doc = (
            load("slips.json", None) if args.use_existing_slips
            else None)
        _generation_id = board_generation.resolve_generation(
            verdicts_data, _existing_slips_doc, run_dir=BASE)
    except board_generation.GenerationConflict as _exc:
        _generation_conflict = str(_exc)
    if args.slips_only and _generation_conflict:
        # Refuse before re-audit, slip building or any file write.
        # A mixed generation slips rebuild must leave the existing
        # slips file bytes exactly as they were.
        raise SystemExit(
            "generation identity conflict, slips withheld: %s"
            % _generation_conflict)
    # B1: story verdicts are optional -- a v3-only board has none.
    story_data = load("story_verdicts.json", {}) or {}
    story_by_id = {s["eventId"]: s
                   for s in (story_data.get("verdicts") or [])
                   if isinstance(s, dict) and s.get("eventId")}
    events = load("events.json")
    # DF-1 (19 Dec 2026): price the 12 score-matrix market names from
    # the stored lambdas and append them record-only to the batch
    # candidate files, so the census and candidate log below count
    # markets the engine genuinely priced. Verdicts already exist at
    # this point and every added row is in_set/eligible False, so
    # selection, slips and booking cannot change. Fail-open: a pricing
    # failure leaves the census honestly lower, never blocks the board.
    try:
        import score_matrix_pricing
        _df1 = score_matrix_pricing.enrich_candidate_files(BASE, events)
        print("[build_report] DF-1 score-matrix record-only rows "
              "added: %d (fixtures without lambdas: %d)"
              % (_df1["added"], _df1["fixtures_without_lambdas"]))
    except Exception as exc:  # noqa: BLE001 -- board must still build
        print("[build_report] DF-1 score-matrix pricing unavailable "
              "(%s: %s) -- census will read lower"
              % (type(exc).__name__, exc), file=sys.stderr)
    msport = load("msport_comparison.json", {}) or {}
    coverage = load("coverage.json", {}) or {}
    # FIX3 Fix 5 (5 Dec 2026): the raw dropdown's new rows read ONE
    # fixture's enrichment record (per-fixture pass, fail-open). This is
    # NOT a wholesale rewire of the dropdown onto enrichment_v2.json —
    # only the listed rows are added; the full rewire stays a follow-up.
    enrichment = load("enrichment_v2.json", None)
    if not isinstance(enrichment, dict):
        enrichment = None
    if not args.use_existing_slips:
        # Fresh exact audit at the final price before slips,
        # cards and header read the label. Gated-slips mode
        # renders the booked board as gated, so it never
        # re-audits under a frozen slip table.
        verdicts, _reaudit_stats = reaudit_stale_verdicts(
            verdicts, enrichment)
        verdicts_data["verdicts"] = verdicts
        persist_repaired_verdicts(
            verdicts_data, verdicts, _reaudit_stats)
        if _reaudit_stats.get("reaudited") \
                or _reaudit_stats.get("reaudit_failed") \
                or _reaudit_stats.get("stale"):
            print("[build_report] evidence re-audit: %s"
                  % _reaudit_stats, file=sys.stderr)
    codes_raw = load("codes.json", None)
    early_codes = load("early_codes.json", None)
    # One cancelled set for the whole render. A code cancelled in
    # the early pass file is cancelled everywhere, including the
    # duplicate main codes entry the booker copied from it.
    cancelled_upper = {code.upper() for _n, code, _l
                       in _cancelled_entries(codes_raw)}
    cancelled_upper |= {code.upper() for _n, code, _l
                        in _cancelled_entries(early_codes)}
    codes = None
    booked_names = {}
    if isinstance(codes_raw, dict):
        for _s in codes_raw.get("slips") or []:
            if isinstance(_s, dict) and _s.get("category") \
                    and _s.get("display_name"):
                booked_names[_s["category"]] = _s["display_name"]
    if isinstance(codes_raw, dict):
        codes = codes_raw.get("codes") or codes_raw
        if not isinstance(codes, dict):
            codes = None
        elif isinstance(codes_raw.get("slips"), list):
            # Achieved-name keys (2.72 odds) don't match slip names
            # (3 odds); category keying resolves every booked slip.
            codes = dict(codes)
            for _s in codes_raw["slips"]:
                if isinstance(_s, dict) and _s.get("category") \
                        and _s.get("code") and not _s.get("cancelled") \
                        and str(_s.get("status") or ""
                                ).strip().lower() not in (
                                    "cancelled", "canceled",
                                    "superseded") \
                        and str(_s.get("code") or ""
                                ).strip().upper() \
                        not in cancelled_upper:
                    codes.setdefault(_s["category"], _s["code"])
        if isinstance(codes, dict):
            # A cancelled code is never rendered as a current slip
            # code, whatever map shape carried it.
            if cancelled_upper:
                cleaned = {}
                for key, value in codes.items():
                    if key in ("cancelled_codes", "superseded_codes",
                               "reissued_codes", "slips", "supersedes"):
                        continue
                    if isinstance(value, str):
                        parts = [part.strip() for part in
                                 value.split(",") if part.strip()
                                 and part.strip().upper()
                                 not in cancelled_upper]
                        if parts:
                            cleaned[key] = ", ".join(parts)
                    else:
                        cleaned[key] = value
                codes = cleaned
    elif isinstance(codes_raw, list):
        # D-21: a bare-list codes.json keys by the booked display
        # name (achieved name when renamed); "category" is the
        # internal name — fall back to it for pre-D-21 files.
        codes = {(c.get("display_name") or c.get("category")):
                 c.get("code")
                 for c in codes_raw if isinstance(c, dict)
                 and not c.get("cancelled")
                 and str(c.get("status") or "").strip().lower()
                 not in ("cancelled", "canceled", "superseded")
                 and str(c.get("code") or "").strip().upper()
                 not in cancelled_upper}
    # D-21: the config display map, so the slip table can resolve a
    # slip's code across the three codes-map keyings (achieved name,
    # config display name, internal name) — see _slip_code(). Fail
    # open: without it the name and category keys still resolve.
    try:
        display = slip_builder.display_map(slip_builder.load_config())
    except Exception:
        display = {}

    ev_by_id = {e["eventId"]: e for e in events}
    verdicts_sorted = sorted(verdicts, key=lambda v: v.get("kickoff_wat", ""))
    tally = Counter(v["verdict"] for v in verdicts_sorted)
    byid = {v["eventId"]: v for v in verdicts_sorted}

    slips = _load_gated_slips() if args.use_existing_slips \
        else build_slips(verdicts_sorted, verdicts_data, codes=codes,
                         events=events, sharp_closes=sharp_closes,
                         story_verdicts=story_by_id,
                         regen_time=datetime.now(timezone.utc),
                         board_type=args.board_type)
    # Overnight code comes from the early pass's early_codes.json, never
    # hardcoded: a stale literal here once named a superseded code
    # (KWTDBC) instead of the real early-pass code. Fall back to the
    # codes dict, and to a code-less note if neither has it.
    overnight_code = None
    early_cancelled = cancelled_upper
    if isinstance(early_codes, dict):
        for s in (early_codes.get("slips") or []):
            if isinstance(s, dict) and s.get("category") == "Overnight" \
                    and not s.get("cancelled") and str(
                        s.get("status") or "").strip().lower() not in (
                        "cancelled", "canceled", "superseded") \
                    and str(s.get("code") or "").strip().upper() \
                    not in early_cancelled:
                overnight_code = s.get("code")
                break
    if not overnight_code and isinstance(codes, dict):
        overnight_code = codes.get("Overnight") or codes.get("overnight")
        if str(overnight_code or "").strip().upper() in cancelled_upper:
            overnight_code = None
    overnight_note = (
        f"Overnight legs are the 22:00 early-pass selections, already booked ({booking_links.codes_text(overnight_code)}) — never re-booked."
        if overnight_code else
        "Overnight legs are the 22:00 early-pass selections, already booked — never re-booked."
    )
    # D-17: the early pass books its own NONSENIOR slip at 22:00 (early
    # non-senior legs never enter the main board's NONSENIOR slip, or
    # the booker would re-book them). Carry it onto the main board as
    # a standing row — visible, never re-booked — the same way the
    # Overnight slip is carried. The standing_code flag filters it out
    # of slips.json below, so the booker never sees it.
    early_nonsenior = None
    early_slips = load("early_slips.json", None)
    if isinstance(early_slips, dict):
        for s in (early_slips.get("slips") or []):
            if isinstance(s, dict) and s.get("name") == "NONSENIOR" and s.get("legs"):
                early_nonsenior = s
                break
    if early_nonsenior is not None:
        ns_code = None
        if isinstance(early_codes, dict):
            for s in (early_codes.get("slips") or []):
                if isinstance(s, dict) and s.get("category") == "NONSENIOR" \
                        and not s.get("cancelled") and str(
                            s.get("status") or "").strip().lower() \
                        not in ("cancelled", "canceled",
                                "superseded") \
                        and str(s.get("code") or "").strip().upper() \
                        not in early_cancelled:
                    ns_code = s.get("code")
                    break
        if not ns_code and isinstance(codes, dict):
            ns_code = codes.get("NONSENIOR") or codes.get("nonsenior")
            if str(ns_code or "").strip().upper() in cancelled_upper:
                ns_code = None
        ns_legs = early_nonsenior["legs"]
        ns_combined = 1.0
        ns_hit = 1.0
        for lg in ns_legs:
            ns_combined *= float(lg["odds"])
            ns_hit *= float(lg["confidence"]) / 100.0
        slips.append({
            "name": "NONSENIOR (early pass)",
            "note": ("Non-senior early-pass selections (00:00-06:00), already booked at 22:00"
                     + (f" ({booking_links.codes_text(ns_code)})"
                        if ns_code else "")
                     + " — never re-booked."),
            "legs": [_leg_object(lg) for lg in ns_legs],
            "leg_summaries": [
                f"{lg['home']} v {lg['away']} — {lg['market']} {lg['outcome']} @ {fmt_odds(lg['odds'])} ({lg['confidence']}%)"
                for lg in ns_legs
            ],
            "combined_odds": ns_combined,
            "hit_rate": ns_hit,
            "standing_code": True,
        })
    # Release gate before booking and delivery (19 Dec 2026):
    # full render path only. --slips-only is a pre-checklist
    # rebuild and skips the gate by design; the cron step 7B
    # full build is the gating build before the booker runs.
    _release_gate_result = None
    if not args.slips_only:
        _release_gate_result = _run_release_gate(
            verdicts_sorted, slips,
            arbiter_promoted=verdicts_data.get(
                "arbiter_promoted", False),
            board_type=args.board_type,
            use_existing_slips=args.use_existing_slips,
            generation_id=_generation_id,
            generation_conflict=_generation_conflict)
    # --use-existing-slips: the gated file on disk IS the board of
    # record -- do not rewrite it (re-serialising would change its
    # bytes and make the checklist's recorded board fingerprint read
    # stale under D3).
    if not args.use_existing_slips:
        # BG-02 (line 340): stamp full slip win chance and trimmer
        # fields at slip build, so slips.json matches the shipped
        # text lines the telegram builder and stamp step print.
        tomorrow_close.stamp_slips(slips)
        # NE27: standing-code rows (empty pool, already booked) are a
        # report concern only — the verifier and checklist consume
        # slips.json, and a 0-leg slip there would read as a booking
        # entry with no code. Filter them out of the written file.
        # F-246: the envelope date is the run date from verdicts.json —
        # a hardcoded 2026-12-02 here stamped every later board with a
        # stale date (the 9 Dec slips.json said 2026-12-02).
        _slips_date = (verdicts_data.get("date")
                       or os.path.basename(os.getcwd()))
        # Preserve the producer recorded native fields,
        # 2 Jan 2027 review: this rewrite used to drop
        # native_artefact_sha256, native_categories and
        # native_status, so artefact reuse worked once
        # and the next report reran the native producer
        # and could replace the promoted population.
        _prior_native = {}
        try:
            with open(os.path.join(BASE, "slips.json"),
                      encoding="utf-8") as _prior_fh:
                _prior_doc = json.load(_prior_fh)
            if isinstance(_prior_doc, dict):
                for _field in ("native_categories",
                               "native_status",
                               "native_artefact_sha256"):
                    if _field in _prior_doc:
                        _prior_native[_field] = \
                            _prior_doc[_field]
        except Exception:
            _prior_native = {}
        # Promoted finals keep their top level stamps and
        # a true rebuild time. See _slips_envelope_flags.
        _slips_doc = {"date": _slips_date,
                   **_slips_envelope_flags(
                       verdicts_data,
                       generation_id=_generation_id,
                       generation_conflict=_generation_conflict),
                   # Board flags travel with the board (16 Dec
                   # 2026): the checklist judges rank order and
                   # R22 under these, not the checker shell.
                   "build_flags": slip_builder.build_flags(),
                   # Stamp the ranking flags the slips were
                   # built with; the checklist verifies
                   # against the stamp, not its own env
                   # (16 Dec 2026 slip-build FAIL).
                   "ranking_flags": slip_builder.ranking_flags(),
                   "board_type": (LAST_EMPTY_MAJORITY_GATE or {}
                                  ).get("board_type"),
                   "empty_majority_gate":
                       LAST_EMPTY_MAJORITY_GATE,
                   "fixture_coverage": LAST_FIXTURE_COVERAGE,
                   **_prior_native,
                   "empty_slips": LAST_EMPTY_SLIPS,
                   "fixture_appearances":
                       LAST_FIXTURE_APPEARANCES,
                   "funnel_census": LAST_FUNNEL_CENSUS,
                   # Exactly 63 ordered rows survive the report
                   # rewrite, so the board that goes out carries
                   # every slip as built, never 26 alone.
                   "emit63": slip_builder.emit63_board(
                       _featured12_report_safe(verdicts), slips,
                       board_date=_slips_date,
                       generation_id=_generation_id,
                       native_slips=_native_entries_for_emit(
                           verdicts_sorted,
                           generation_id=_generation_id,
                           events=events) or None),
                   "note": "Leg lists for booking. Re-read live odds at booking; book at whatever live odds for the chosen market; drop a leg only if its market is no longer offered or its kickoff is inside 30 minutes. "
                           + overnight_note,
                   "slips": [{k: s.get(k) for k in ("name", "category", "note", "metrics_line", "legs", "combined_odds", "hit_rate", "empty_reason", "pool_counts", "joint_honesty", "overlap", "honesty", "joint_rates", "full_slip_win_chance_pct", "trim_warning", "trim_suggested_leg", "trim_raised_chance_pct", "bg02_status", "bg02_reason", "qualified", "shortfall", "fixture_coverage", "singles")}
                             for s in slips if not s.get("standing_code")]}
        # GP Fix 4: a slips-only rebuild on unstamped (pre-Arbiter)
        # verdicts is stamped provisional by name. Its Best 40 rows
        # print pool absent, so it must never replace promoted Best 40
        # rows with empty ones: the promoted rows stay intact.
        _unstamped = not any(
            isinstance(v, dict) and isinstance(v.get("arbiter"), dict)
            for v in verdicts)
        if args.slips_only and _unstamped:
            _slips_doc["provisional"] = True
            _slips_doc["provisional_reason"] = (
                "pre-Arbiter slips rebuild: no Arbiter stamps on the "
                "verdicts")
            try:
                with open(os.path.join(BASE, "slips.json"),
                          encoding="utf-8") as _old_fh:
                    _old = json.load(_old_fh)
            except Exception:
                _old = {}
            _old_best = {}
            for _row in (_old.get("slips") or []):
                if isinstance(_row, dict) and "Best 40" in str(
                        _row.get("name")) and _row.get("legs"):
                    _old_best[str(_row.get("name"))] = _row
            for _idx, _row in enumerate(_slips_doc["slips"]):
                if "Best 40" not in str(_row.get("name")):
                    continue
                if _row.get("legs"):
                    continue
                _reason = "%s %s" % (_row.get("empty_reason") or "",
                                     _row.get("note") or "")
                if "pool absent" not in _reason:
                    continue
                _kept = _old_best.get(str(_row.get("name")))
                if _kept:
                    _slips_doc["slips"][_idx] = dict(_kept)
        with open(os.path.join(BASE, "slips.json"), "w", encoding="utf-8") as f:
            json.dump(_slips_doc, f, indent=2)
    # Lane 112: the release gate and the Arbiter producer
    # judged the board before this build rewrote slips.json.
    # Lane 123: only a full build may bind those records to
    # the written slips, and the release record binds only
    # when its gate passed in this same process. A slips only
    # rebuild binds neither record, so an older pass keeps
    # its older fingerprint and composition refuses the
    # changed board instead of laundering the pass. The
    # release producer stamp is recorded after slips.json is
    # final and after the governing records are bound, so the
    # judged fingerprint and artefact hashes describe the real
    # board being rendered and the stamped record content hash
    # covers its final board_content_fingerprint.
    if args.use_existing_slips:
        # The emit above did not run, so ensure the native
        # artefact here. On the normal path the emit helper
        # already reused or built the one artefact for this
        # generation, and rerunning Oracle here could replace
        # the population the promotion gate counted.
        _native_entries_for_emit(
            verdicts_sorted, generation_id=_generation_id,
            events=events)
    _bind_governing_records_after_build(
        BASE, args.slips_only, _release_gate_result)
    if not args.slips_only:
        _record_release_producer_stamp(
            BASE, _generation_id, _release_gate_result)
    if args.slips_only:
        print(f"[build_report] slips.json rebuilt "
              f"({len(slips)} slips) — report render skipped (--slips-only)")
        return 0

    # Dashboard numbers. DS19 Q6/Q14: one build time drives the
    # bookable rule, started split and header times; printed counts
    # assert against parsed totals before anything renders.
    build_time = datetime.now(timezone.utc)
    if True:
        board_presentation.assert_board_counts(
            {"fixtures": len(verdicts_sorted),
             "selections": tally.get("SELECTION", 0),
             "no_bets": tally.get("NO_BET", 0)}, verdicts_sorted)
    bookable = [v for v in verdicts_sorted if v["verdict"] == "SELECTION"
                and (board_presentation.bookable(v, build_time))]
    started_fixtures = [v for v in verdicts_sorted
                        if True
                        and board_presentation.started(v, build_time)]
    # Mean confidence is a selections statistic: no-bet verdicts carry
    # confidence=None (nothing was priced) and must neither drag the mean
    # toward 0 nor crash the build. Only selections with a recorded
    # confidence count.
    confs = [v["confidence"] for v in bookable
             if isinstance(v.get("confidence"), (int, float))]
    mean_conf = sum(confs) / len(confs) if confs else 0.0
    # A3/C2: headlines from the slip-eligible, non-thin,
    # not-NOT_SUPPORTED pool; value means EV. See dashboard_honesty_html.
    ev_pos = [v for v in bookable if (_ev_pts(v) or 0) > 0]
    dashboard_html = dashboard_honesty_html(verdicts_sorted, build_time)
    # Future selections index first (20 Dec 2026): on a late
    # board most fixtures have started, so the bookable
    # selections are indexed before the slip codes and the
    # fixture cards, each linking to its card. The count
    # reconciliation beside it names every excluded fixture.
    _anchor_by_id = {v["eventId"]: "f%d" % i
                     for i, v in enumerate(verdicts_sorted, 1)}
    future_index_html = future_selections_index_html(
        verdicts_sorted, build_time, anchor_by_id=_anchor_by_id)
    _listed_raw = load("fixtures.json", None)
    if isinstance(_listed_raw, list):
        _listed = _listed_raw
    elif isinstance(_listed_raw, dict) and isinstance(
            _listed_raw.get("fixtures")
            or _listed_raw.get("events"), list):
        _listed = (_listed_raw.get("fixtures")
                   or _listed_raw.get("events"))
    else:
        _listed = None
    _excluded_doc = load("excluded_fixtures.json", None)
    _excluded = []
    if isinstance(_excluded_doc, dict):
        _excluded = _excluded_doc.get("excluded_fixtures") or []
    elif isinstance(_excluded_doc, list):
        _excluded = _excluded_doc
    if not _excluded and isinstance(coverage, dict):
        _excluded = coverage.get("excluded_fixtures") or []
    reconciliation_html = count_reconciliation_html(
        _listed, verdicts_sorted, _excluded)
    membership = slip_membership(slips)

    # Group fixtures by time block
    blocks = {}
    started_items = []
    for i, v in enumerate(verdicts_sorted, 1):
        if True and \
                board_presentation.started(v, build_time):
            started_items.append((i, v))
            continue
        key, label = time_block(kickoff_hour(v))
        blocks.setdefault(key, (label, []))[1].append((i, v))

    order = ["early", "morning", "afternoon", "evening"]
    fixture_html = []
    for key in order:
        if key not in blocks:
            continue
        label, items = blocks[key]
        fixture_html.append(f"<h2 id='block-{key}'>{esc(label)} ({len(items)} fixtures)</h2>")
        for n, v in items:
            event = ev_by_id.get(v["eventId"]) or {}
            fixture_html.append(fixture_card(
                n, v, event, msport.get(v["eventId"]),
                story=story_by_id.get(v["eventId"]),
                enrich=(enrichment or {}).get(v["eventId"]),
                membership=membership, now=build_time))
    if started_items:
        fixture_html.append(
            f"<h2 id='block-started'>Started, not bookable "
            f"({len(started_items)} fixtures)</h2>"
            "<p class='sub'>Kickoff is inside the 30 minute booking "
            "buffer or already past. Analysis only: never counted "
            "as selections and never in slips.</p>")
        for n, v in started_items:
            event = ev_by_id.get(v["eventId"]) or {}
            fixture_html.append(fixture_card(
                n, v, event, msport.get(v["eventId"]),
                story=story_by_id.get(v["eventId"]),
                enrich=(enrichment or {}).get(v["eventId"]),
                membership=membership, now=build_time))

    # Excluded fixtures are listed, never silently filtered.
    _fixtures_list = load("fixtures.json", []) or []
    _excluded_doc = load("excluded_fixtures.json", {}) or {}
    _recon = board_presentation.excluded_reconciliation(
        _fixtures_list if isinstance(_fixtures_list, list) else [],
        verdicts_sorted, _excluded_doc)
    if _recon["excluded"] or _recon["unexplained"]:
        fixture_html.append(
            "<h2 id='block-excluded'>Excluded fixtures (%d)</h2>"
            "<p class='sub'>Listed %d = reported %d + excluded %d. "
            "These fixtures were not analysed and are in no slip; "
            "the reason is named for each one.</p><ul>%s</ul>"
            % (len(_recon["excluded"]), _recon["listed"],
               _recon["reported"], _recon["excluded_count"],
               "".join(
                   "<li>%s v %s, %s, kickoff %s, %s: %s</li>" % (
                       esc(r.get("home") or "?"),
                       esc(r.get("away") or "?"),
                       esc(r.get("league") or "?"),
                       esc(r.get("ko") or "?"),
                       esc(r.get("eventId") or "?"),
                       esc(r.get("reason_text") or r.get("reason")
                           or "excluded"))
                   for r in _recon["excluded"])))
        if _recon["unexplained"]:
            fixture_html.append(
                "<p><b>Count fault:</b> %d listed fixture(s) have "
                "neither a verdict nor a named exclusion: %s</p>"
                % (len(_recon["unexplained"]),
                   esc(", ".join(str(f.get("eventId"))
                                 for f in _recon["unexplained"]))))
    notes = verdicts_data.get("notes") or []
    run_date_str = verdicts_data.get("date", "2026-12-01")
    verifier_swaps_html = verifier_swaps_section(run_date_str)
    vdata = load("verifier_result_%s.json" % run_date_str, None) \
        or load("verifier_result_%s.json" % str(run_date_str)[:10], None)
    if vdata:
        _vk = {}
        for _r in ((load("verifier_swaps_%s.json" % run_date_str, None) or {}).get("records") or []):
            _vk[_r.get("kind", "?")] = _vk.get(_r.get("kind", "?"), 0) + 1
        verifier_line = ("<p><b>%s</b></p>" % esc(verifier_headline(
            vdata, _vk.get("swap", 0), _vk.get("correction", 0),
            _vk.get("label", 0))))
    else:
        verifier_line = "<p><b>Verifier:</b> not run for this board.</p>"
    checklist_html = checklist_section()
    # Weekday is always COMPUTED from the run date — never hardcoded.
    run_date = parse_run_date(verdicts_data.get("date"))
    report_date_long = run_date.strftime("%A %-d %B %Y")  # e.g. Tuesday 1 December 2026
    revised_banner = ""
    revised_title = ""
    if _revised_pairs:
        import revised_board as _rb
        _new_codes = []
        if isinstance(codes, dict):
            _new_codes += [part.strip() for c in codes.values()
                           if isinstance(c, str)
                           for part in c.split(",")]
        if isinstance(codes_raw, dict):
            _new_codes += [sl.get("code")
                           for sl in codes_raw.get("slips") or []
                           if isinstance(sl, dict)]
        try:
            _rb.assert_disjoint(_revised_pairs, _new_codes)
        except ValueError as exc:
            ap.error(str(exc))
        revised_banner = _rb.revised_banner_html(
            report_date_long, _revised_pairs)
        revised_title = "REVISED / FRESH — "
    remaining_banner = remaining_fixtures_banner_html(
        slips, LAST_EMPTY_MAJORITY_GATE)
    if remaining_banner and not revised_title:
        revised_title = "Remaining fixtures, "
    # D-20 (10 Dec 2026): scored-share census in the board header.
    # Fail-open: a census that cannot be computed is printed as
    # unavailable, never a guessed zero, and never blocks the board.
    # The census is written to scored_share.json for the checklist.
    _ss_stat = ""
    _ss_note = ""
    _ss_census = None
    try:
        import scored_share
        _ss_census = scored_share.compute_scored_share(
            BASE, events=events, verdicts=verdicts)
        scored_share.write_scored_share(BASE, _ss_census)
        _ss_stat = scored_share.header_stat_html(_ss_census)
        _ss_note = scored_share.header_note_html(_ss_census)
    except Exception as exc:  # noqa: BLE001 -- the board must still build
        _ss_stat = ('<div class="stat"><b>n/a</b>Markets scored '
                    '(census unavailable)</div>')
        _ss_note = ('<p class="note"><b>Markets scored: census unavailable'
                    '.</b> %s — the share is not printed rather than '
                    'guessed.</p>' % esc(str(exc)))

    # Yesterday's post-mortem strip (step 5): render the previous run day's
    # post_mortem_strip.md when present; otherwise the Day-1 note.
    def _md_bold(t):
        parts = t.split("**")
        out = []
        for i, seg in enumerate(parts):
            out.append(f"<b>{seg}</b>" if i % 2 == 1 else seg)
        return "".join(out)

    from datetime import timedelta as _td
    _prev_day = (run_date - _td(days=1)).strftime("%Y-%m-%d")
    _pm_path = os.path.join(os.path.dirname(BASE), _prev_day, "post_mortem_strip.md")
    _pm_label = (board_presentation.postmortem_label(run_date_str)
                 if True else "Yesterday")
    if os.path.exists(_pm_path):
        _pm_items = []
        for _ln in open(_pm_path, encoding="utf-8").read().splitlines():
            _ln = _ln.strip()
            if _ln.startswith("- "):
                _pm_items.append(f"<li>{_md_bold(esc(_ln[2:]))}</li>")
        postmortem_html = ("<div class='postmortem'><h3>%s post-mortem</h3><ul>" % esc(_pm_label)
                           + "".join(_pm_items) + "</ul></div>") if _pm_items else ""
    else:
        postmortem_html = ("<p class='note'><b>No %s post-mortem strip.</b> There is no "
                           "previous day to score against. From tomorrow, this header carries yesterday's results, hit rate, "
                           "ROI and calibration by odds band.</p>" % esc(_pm_label))

    # D-19 (10 Dec 2026): publish the frozen calibration (fit sample
    # size + Brier score) in the board header.
    calibration_html = _calibration_line_html(BASE)
    information_html = _information_test_html(BASE)
    ad_html = ad_wiring_section(verdicts_sorted, slips, events,
                                coverage=coverage,
                                enrichment=enrichment)
    # A4/D4: one coverage manifest for dashboard, fixture header
    # and Notes; Notes generated from it, never hand-quoted shares.
    manifest = coverage_manifest(coverage, _ss_census, verdicts_sorted)
    cov_line = coverage_manifest_text(manifest)
    notes_section = notes_html(manifest, verdicts_sorted, notes=notes)
    odds_line = odds_age_line(verdicts_sorted, events, now=build_time)
    _delivery = verdicts_data.get("delivered_at") or "not yet delivered"
    # Real cutoff: a recorded booking cutoff when present, else the
    # earliest bookable kickoff at build (build + buffer). Never a
    # repeat of build time dressed as a cutoff.
    _cutoff_time = board_presentation.parse_time(
        verdicts_data.get("booking_cutoff")
        or verdicts_data.get("cutoff_time"))
    if _cutoff_time is None:
        from datetime import timedelta as _buffer_td
        _cutoff_time = build_time + _buffer_td(
            minutes=board_presentation.BOOKABLE_BUFFER_MINUTES)
    header_times = (
        f"Built {build_time.strftime('%Y-%m-%d %H:%M Coordinated Universal Time')}; "
        f"delivery {_delivery}; booking cutoff: kickoff after "
        f"{_cutoff_time.strftime('%H:%M Coordinated Universal Time')} at build (more than "
        f"30 minutes after booking; booking re-checks).")
    _scored_days = verdicts_data.get("scored_days")
    _sample = (verdicts_data.get("graded_sample_size")
               or verdicts_data.get("sample_size"))
    if _sample is None:
        try:
            _newest = _newest_frozen_path(BASE)
            if _newest:
                with open(_newest, encoding="utf-8") as _fh:
                    _sample = (json.load(_fh).get("fit") or {}).get("fit_n")
        except Exception:
            _sample = None
    if _scored_days is None:
        _it = load("information_test.json", None)
        if isinstance(_it, dict):
            _scored_days = _it.get("scored_days") or _it.get("days")
    verdicts_data["scored_days"] = _scored_days
    verdicts_data["graded_sample_size"] = _sample
    interim_line = board_presentation.interim_confidence_line(
        _scored_days, _sample)
    try:
        _config_line = release_gates.board_config_line()
    except Exception as exc:
        raise RuntimeError(
            "release_gates board_config_line failed, board "
            "withheld: %s" % exc)
    # Structured data first: the doc below prints its counts, so
    # assignment must precede rendering (High A).
    _board_data = board_presentation.board_data(
        verdicts_sorted, build_time,
        delivery_time=verdicts_data.get("delivered_at"),
        cutoff_time=_cutoff_time, scored_days=_scored_days,
        sample_size=_sample, enrichment=enrichment,
        events=ev_by_id)
    if _generation_id:
        _board_data["generation_id"] = _generation_id
    if _generation_conflict:
        _board_data["generation_conflict"] = _generation_conflict
    # Combined reports gate decisions: publish the measurement on
    # every board. The lawful share counts real expected goals
    # selections only. Proxy or mirrored values are named
    # separately and never count toward lawful coverage, and a
    # shadow source share never counts either, so zero real
    # coverage is reported loudly and never invented.
    _sels = [v for v in verdicts_sorted if isinstance(v, dict)
             and v.get("verdict") == "SELECTION"]
    _xg_counts = gate_measurement_registry. \
        expected_goals_coverage_counts(_sels)
    gate_html = gate_measurement_registry.gate_section_html(
        scored_days=_scored_days
        if isinstance(_scored_days, int) else None,
        expected_goals_coverage=_xg_counts["lawful_share"],
        proxy_or_mirrored_coverage=_xg_counts[
            "proxy_or_mirrored_share"])

    hero_html = public_hero(
        "Today's football board, clear at a glance.",
        "Start with the summary. Use the slip cards when you want a code. "
        "Use the fixture cards when you want the final pick and the reason. "
        "Open a detail section only when you need the audit trail.",
        [report_date_long, "%d fixtures" % len(verdicts_sorted),
         "Future fixtures first",
         "Codes load slips only. No stake is placed."])
    doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{(('<meta name="board-generation" content="' + esc(_generation_id) + '">'
     '<meta name="board-generation-id" content="' + esc(_generation_id) + '">')
    if _generation_id else '')}
<title>{revised_title}GOAT AI, daily report, {report_date_long}</title>
<style>{CSS}</style></head>
<body>{hero_html}
<nav aria-label="Report sections"><div class="nav-inner">
<a href="#summary">Summary</a><a href="#codes">Slip codes</a>
<a href="#fixtures">Fixtures</a>
<a href="#future-selections">Future selections</a>
<a href="#checks">Checks</a><a href="#notes">Notes</a></div></nav>
<main>
{revised_banner}
{remaining_banner}
<section id="summary"><h2>Summary</h2>
<p class="lede">Start here. Booked slips come next. Empty slips are
grouped after them with plain reasons. Fixture cards and audit detail
come later.</p>
<p class="sub">{len(verdicts_sorted)} fixtures analysed. Estimated
chance is judgement today, not a proven hit rate. Booking checks live
odds again before a code is made.</p>
<div class="statgrid">
<div class="stat tile reveal" style="--i:0"><b>{_board_data['header']['counts']['slip_eligible']}</b><span>Can be used in slips</span></div>
<div class="stat tile reveal" style="--i:1"><b>{_board_data['header']['counts']['watchlist']}</b><span>Analysis only</span></div>
<div class="stat tile reveal" style="--i:2"><b>{_board_data['header']['counts']['started']}</b><span>Already started</span></div>
<div class="stat tile reveal" style="--i:3"><b>{_board_data['header']['counts']['no_bets']}</b><span>No bet</span></div>
<div class="stat tile reveal" style="--i:4"><b>{mean_conf:.1f}%</b><span>Average estimated chance</span></div>
<div class="stat tile reveal" style="--i:5"><b>{len(ev_pos)} of {len(bookable)}</b><span>Priced better than fair value</span></div>
{_ss_stat}
</div>
<div class="panel"><h3>What needs care</h3>
<p>{esc(odds_line)}</p>
<p>Data limits are named on each fixture card. Missing data reads
Not publicly available and is never invented.</p></div>
{dashboard_html}
</section>

<section id="codes"><h2>Slip codes, SportyBet</h2>
<p class="lede">Each card has one job. It shows the slip name, the legs,
the combined odds, the estimated hit rate, and the SportyBet code with its
load link. Empty and short slips keep their plain reason on the card.</p>
<p class="lede">{esc(_support_composition_line(slips))}</p>
<p class="lede">{esc(_fixture_coverage_line(LAST_FIXTURE_COVERAGE))}</p>
{_cancelled_codes_html(codes_raw, [early_codes])}
{codes_section_html(slips, codes, display, booked_names=booked_names, verdicts=verdicts_sorted, booked_entries=(codes_raw.get("slips") if isinstance(codes_raw, dict) else codes_raw if isinstance(codes_raw, list) else None), cancelled_codes=cancelled_upper, regen_time=build_time)}
</section>

<section id="fixtures"><h2>Fixtures, {len(verdicts_sorted)} in kickoff order</h2>
<p class="lede">The final pick is the large panel on each card. Reasoning,
raw data, and the market inventory stay hidden until you open them.</p>
<p class="sub">Future fixtures first. Started fixtures are grouped at the end.</p>
<div class="fixtures">{''.join(fixture_html)}</div>
</section>

{future_index_html}

<section id="checks"><h2>Checks and audit detail</h2>
<p class="lede">This detail sits after the decisions. It supports the board
without scattering audit tables through the main reading path.</p>
<p class="sub">{esc(interim_line)} {esc(header_times)} {esc(_config_line)}</p>
<p><b>Data coverage.</b> {esc(cov_line)}</p>
{verifier_line}
{_ss_note}
{reconciliation_html}
{postmortem_html}
{calibration_html}
{information_html}
{gate_html}
{ad_html}
{market_diversity_section(verdicts, events)}
{p0_live_section(verdicts, events, run_dir=BASE, date=run_date_str)}
{p1_shadow_section(run_dir=BASE, date=run_date_str)}
{audit_live_section(run_dir=BASE, date=run_date_str)}
{verifier_swaps_html}
{checklist_html}
</section>

<section id="notes"><h2>Notes, data quality and sources</h2>
<footer>{notes_section}</footer></section>
</main><script>{REPORT_JS}</script></body></html>"""

    out = os.path.join(BASE, "report.html")
    # Whole reader surface proof (lane 114): recorded rationale
    # and evidence text the generator does not own is rewritten
    # into full words at the output boundary, and the finished
    # document is scanned whole. Anything banned remaining
    # fails the build closed before any file is written, so a
    # wording failure never leaves new board data beside a
    # stale report from an earlier generation.
    import reader_wording
    exact_codes = _report_exact_codes(
        codes, codes_raw, early_codes, _revised_pairs)
    doc = reader_wording.clean_and_scan(
        _scrub_template_text(board_presentation.clean_dashes(doc)),
        "report", exact_values=exact_codes)
    with open(out, "w", encoding="utf-8") as f:
        f.write(doc)
    with open(os.path.join(BASE, "board_data.json"), "w",
              encoding="utf-8") as f:
        json.dump(_board_data, f, indent=2)
    try:
        import arbiter_signed_final_proof as _signed_final_proof
        _signed_final_proof.write_signed_final_proof(
            BASE, verdicts=verdicts_data,
            arbiter=load("arbiter_record.json", None),
            slips=load("slips.json", slips),
            booking=load("booking_%s.json" % run_date_str, None),
            codes=codes_raw, board_data=_board_data, report_html=doc)
    except Exception as _proof_exc:
        print(f"[build_report] signed final proof failed: "
              f"{_proof_exc}", file=sys.stderr)
        return 1
    print(f"Wrote {out}: {os.path.getsize(out) / 1024 / 1024:.2f} MB")
    if getattr(args, "checklist_closeout", None):
        rc = run_checklist_closeout(
            BASE, args.checklist_closeout,
            booking_name="booking_%s.json" % run_date_str)
        if rc:
            print(f"[build_report] checklist close-out exit {rc}",
                  file=sys.stderr)
            return rc
    print(f"Fixtures rendered: {len(verdicts_sorted)}")
    print(f"Slips: {len(slips)}")
    inv_total = sum(len((ev_by_id.get(v['eventId']) or {}).get('odds', {}).get('markets') or [])
                    for v in verdicts_sorted)
    print(f"Inventory rows rendered: {inv_total}")


if __name__ == "__main__":
    main()
