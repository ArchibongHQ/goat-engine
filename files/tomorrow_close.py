#!/usr/bin/env python3
"""Tomorrow-close wiring: lines 42, 46 and 340 (18 Dec 2026).

One shared home for the three capture shapes the shipped run must
carry, reused by run_checklist.py, build_report.py and
build_telegram_codes_message.py so the numbers cannot drift:

- Line 42: pivot fields normalised to top level on every pivoted
  verdict, plus the reconciliation block for checklist item
  an-no-under, computed from the final shipped verdicts.
- Line 46: the preview four-condition block for an-previews.
- Line 340: BG-02 full slip win chance and trimmer warning. The
  maths mirrors viewSlip in app/public-app/slip-tools.mjs exactly
  (product of leg confidence, trim suggested on 5+ legs below 25
  percent, trimmed slip keeps the strongest half). The shipped
  text renderers are Python and cannot import the .mjs module, so
  the pure computation lives here once and the parity is pinned by
  test_tomorrow_close_wiring against the same fixture shape the
  slip-tools test uses. No chance is invented: a leg with no
  confidence makes the slip unavailable, with the reason recorded.

CLI: python3 tomorrow_close.py stamp --run-dir <run folder>
Stamps verdicts.json pivot and preview fields, slips.json BG-02
fields, and appends the BG-02 block to report.md and
main_chat_board_delivery.txt when they exist. Idempotent: a second
run replaces the marked block, never duplicates it. The Telegram
codes message carries the same lines inline from its builder.
"""
import argparse
import json
import math
import os
import re
import stat
import sys
import tempfile

import board_generation

TRIM_MIN_LEGS = 5
TRIM_MAX_CHANCE_PCT = 25
BG02_MARKER = "## Slip trimmer check (BG-02)"


def _num(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


# --- Line 42: pivot normalisation and reconciliation -----------------

def is_under_or_gg_no(market, outcome, family=None):
    """True when a shipped selection is Under-direction or GG-No."""
    # One fence, one home: market_register.is_under_direction.
    # The local copy looked for "under 1.5" in the market name,
    # so the template spelling "Both Halves Under X.5" outcome
    # Yes was missed and Or Under combos were never checked.
    from market_register import is_under_direction as _shared
    return _shared(market, outcome, family)


def _is_handicap_landing(landing, family, doctrine):
    if family in ("asian_handicap", "handicap", "handicap_3way"):
        return True
    landing_kind = (doctrine or {}).get("pivot_landing") or ""
    if landing_kind.endswith("_handicap") and \
            not landing_kind.endswith("_non_handicap"):
        return True
    return bool(re.match(r"(asian\s+)?handicap\b",
                         (landing or "").strip(), re.IGNORECASE))


def normalize_verdict(v):
    """Stamp top-level pivot fields on one verdict, in place.

    The three pivot producers record in three shapes (doctrine
    pivoted_to, batch pivot_target, top-level original). Capture
    reads one shape: every pivoted verdict carries the original
    market, the landing market, why that landing is the best
    dominant-team market, and whether Asian Handicap was used.
    Best-dominant is claimed only where the record proves it: a
    doctrine story-aligned or global landing, or a batch record
    naming the dominant team and its target. Anything else stamps
    False, so reconciliation fails honestly instead of inventing
    proof. Returns True when the verdict is a pivot.
    """
    if not isinstance(v, dict):
        return False
    rec = v.get("pivot_record") if isinstance(
        v.get("pivot_record"), dict) else {}
    if not v.get("pivoted") and not rec:
        return False
    v["pivoted"] = True
    original = (v.get("pivot_original_market")
                or v.get("original_under_market")
                or rec.get("original_under_market")
                or rec.get("original_market"))
    landing = (rec.get("pivoted_to") or rec.get("pivot_target")
               or v.get("pivot_landing_market"))
    if not landing and v.get("market"):
        landing = ("%s %s" % (v.get("market"),
                              v.get("outcome") or "")).strip()
    doctrine = rec.get("doctrine") if isinstance(
        rec.get("doctrine"), dict) else {}
    landing_kind = doctrine.get("pivot_landing") or ""
    family = rec.get("pivot_target_family") or (
        v.get("market_family") if landing and v.get("market")
        and landing.startswith(str(v.get("market"))) else None)
    is_best = False
    reason = None
    if landing_kind.startswith("story_aligned"):
        is_best = True
        reason = ("Story-aligned landing chosen by the doctrine "
                  "selector as the best dominant-team market the "
                  "story supports (%s)." % landing_kind)
    elif landing_kind.startswith("global_"):
        is_best = True
        reason = ("No story-aligned candidate existed, so the pivot "
                  "landed on the best non-Under market overall "
                  "(%s), labelled as a fall-through." % landing_kind)
    elif rec.get("dominant_team") and rec.get("pivot_target"):
        is_best = True
        reason = ("Batch pivot to the best %s dominant-team market "
                  "the story supports, with %d Asian Handicap "
                  "line(s) considered and recorded."
                  % (rec.get("dominant_team"),
                     len(rec.get("ah_considered") or [])))
    elif rec.get("pivot_is_best_dominant_market") is True:
        is_best = True
        reason = ("Pivot record states this landing is the best "
                  "dominant-team market.")
    if not reason:
        reason = ("No record proves this landing is the best "
                  "dominant-team market, so it is not claimed.")
    ah_used = bool(landing and is_best
                   and _is_handicap_landing(landing, family, doctrine))
    v["pivot_original_market"] = original
    v["pivot_landing_market"] = landing
    v["pivot_landing_reason"] = reason
    v["pivot_is_best_dominant_market"] = bool(is_best and landing)
    v["pivot_asian_handicap_used"] = ah_used
    return True


def normalize_verdicts(verdicts):
    """Normalise pivots and preview fields on every verdict."""
    pivots = 0
    for v in verdicts or []:
        if normalize_verdict(v):
            pivots += 1
        if isinstance(v, dict):
            _normalize_preview_fields(v)
    return pivots


def _normalize_preview_fields(v):
    """Per-fixture preview fields capture reads (line 46)."""
    status = v.get("preview_status")
    found = v.get("previews_found")
    v["searched_ok"] = found if status == "searched" else None
    attempts = v.get("preview_retry_attempts")
    if not isinstance(attempts, list):
        v["preview_retry_attempts"] = []
    if v.get("depth_exhausted") is True and status == "searched":
        tried = v.get("queries_tried") or []
        v["no_further_previews_note"] = (
            "no further previews exist; %d quer%s tried, %s source(s) "
            "found" % (len(tried), "y" if len(tried) == 1 else "ies",
                       found))
    elif "no_further_previews_note" not in v:
        v["no_further_previews_note"] = None


def pivot_reconciliation(verdicts):
    """Reconciliation block for an-no-under, from final verdicts.

    Reads the top-level fields only. A pivot whose original market
    sits only inside pivot_record does not reconcile: that split
    shape is exactly the 18 Dec gap this block exists to catch.
    """
    vs = [v for v in verdicts or [] if isinstance(v, dict)]
    selections = [v for v in vs if v.get("verdict") == "SELECTION"]
    under = sum(1 for v in selections if is_under_or_gg_no(
        v.get("market"), v.get("outcome"), v.get("market_family")))
    pivoted = [v for v in vs if v.get("pivoted")]
    records = [v for v in vs if isinstance(v.get("pivot_record"), dict)
               and v.get("pivot_record")]
    originals = [v for v in pivoted if v.get("pivot_original_market")]
    landings = [v for v in pivoted if v.get("pivot_landing_market")]
    missing_original = len(pivoted) - len(originals)
    missing_landing = len(pivoted) - len(landings)
    not_best = sum(1 for v in pivoted
                   if v.get("pivot_is_best_dominant_market") is not True)
    ah_not_best = 0
    for v in pivoted:
        rec = v.get("pivot_record") or {}
        doctrine = rec.get("doctrine") or {}
        if _is_handicap_landing(v.get("pivot_landing_market"),
                                rec.get("pivot_target_family"),
                                doctrine) and \
                v.get("pivot_is_best_dominant_market") is not True:
            ah_not_best += 1
    counts = [len(pivoted), len(records), len(originals), len(landings)]
    reconciled = (under == 0 and len(set(counts)) == 1
                  and missing_original == 0 and missing_landing == 0
                  and not_best == 0 and ah_not_best == 0)
    return {
        "under_or_gg_no_selections": under,
        "pivoted_true_count": len(pivoted),
        "pivot_record_count": len(records),
        "pivot_original_market_count": len(originals),
        "pivot_landing_market_count": len(landings),
        "pivots_missing_original": missing_original,
        "pivots_missing_landing": missing_landing,
        "pivots_not_best_dominant": not_best,
        "asian_handicap_not_best_count": ah_not_best,
        "reconciled": reconciled,
    }


# --- Line 46: preview four conditions --------------------------------

def preview_four_conditions(verdicts, searched_ok=None,
                            retry_owed_count=None,
                            top_uncertain_below_10_without_note_count=None):
    """Four-condition block for an-previews.

    searched_ok is the {eventId: count} map from the persisted
    preview search file, read independently of the verdicts, so
    agreement is a real cross-check and not a tautology. A missing
    map disagrees by definition: agreement cannot be claimed from
    one side alone.
    """
    vs = [v for v in verdicts or [] if isinstance(v, dict)]
    seen, uniq = set(), []
    for i, v in enumerate(vs):
        key = v.get("eventId") or ("row", i)
        if key not in seen:
            seen.add(key)
            uniq.append(v)
    known = sum(1 for v in uniq if v.get("preview_status"))
    found_total = sum(_num(v.get("previews_found")) or 0 for v in uniq)
    if isinstance(searched_ok, dict):
        ok_total = sum(_num(searched_ok.get(v.get("eventId"))) or 0
                       for v in uniq)
        agrees = all(
            (_num(v.get("previews_found")) or 0)
            == (_num(searched_ok.get(v.get("eventId"))) or 0)
            for v in uniq)
    else:
        ok_total = None
        agrees = False
    block = {
        "preview_status_known_count": known,
        "fixture_count": len(uniq),
        "retry_owed_count": retry_owed_count,
        "top_uncertain_below_10_without_note_count":
            top_uncertain_below_10_without_note_count,
        "previews_found_total": int(found_total)
            if float(found_total).is_integer() else found_total,
        "searched_ok_total": (int(ok_total)
                              if ok_total is not None
                              and float(ok_total).is_integer()
                              else ok_total),
        "previews_found_agrees": agrees,
    }
    block["all_four_met"] = bool(
        known == len(uniq) and len(uniq) > 0
        and retry_owed_count == 0
        and top_uncertain_below_10_without_note_count == 0
        and agrees)
    return block


# --- Line 340: BG-02 slip trimmer ------------------------------------

def _leg_confidence(leg):
    for key in ("c_hat", "confidence", "confidencePct"):
        value = _num(leg.get(key)) if isinstance(leg, dict) else None
        if value is not None:
            return value
    return None


def _leg_label(leg):
    home = leg.get("home") or leg.get("game") or "?"
    away = leg.get("away")
    game = "%s v %s" % (home, away) if away else str(home)
    market = leg.get("market") or ""
    outcome = leg.get("outcome") or leg.get("selection") or ""
    pick = ("%s %s" % (market, outcome)).strip()
    return "%s (%s)" % (game, pick) if pick else game


def _chance_pct(confidences):
    product = 1.0
    for c in confidences:
        product *= c / 100.0
    return round(product * 100 * 10000) / 10000


def fmt_pct(value):
    """One decimal, two decimals under 1 percent, never 0.0."""
    if value < 1:
        return "%.2f" % value
    return "%.1f" % value


def bg02_fields(slip):
    """BG-02 fields for one slip, mirroring viewSlip in slip-tools.

    The raised chance is the trimmed slip chance from viewSlip
    (strongest half kept); the named leg is the weakest leg, the
    first one the trim removes.
    """
    legs = slip.get("legs") if isinstance(slip, dict) else None
    legs = legs if isinstance(legs, list) else []
    base = {"full_slip_win_chance_pct": None, "trim_warning": None,
            "trim_suggested_leg": None, "trim_raised_chance_pct": None,
            "bg02_status": "unavailable", "bg02_reason": None}
    if not legs:
        base["bg02_reason"] = "no legs on this slip"
        return base
    confidences = [_leg_confidence(leg) for leg in legs]
    if any(c is None or c <= 0 or c > 100 for c in confidences):
        base["bg02_reason"] = ("a leg has no confidence, so no "
                               "chance is guessed")
        return base
    chance = _chance_pct(confidences)
    base.update({"full_slip_win_chance_pct": chance,
                 "bg02_status": "ok", "bg02_reason": None})
    if len(legs) >= TRIM_MIN_LEGS and chance < TRIM_MAX_CHANCE_PCT:
        ranked = sorted(zip(confidences, legs),
                        key=lambda pair: pair[0], reverse=True)
        keep = math.ceil(len(legs) / 2)
        trimmed = [c for c, _leg in ranked[:keep]]
        raised = _chance_pct(trimmed)
        weakest = min(zip(confidences, legs), key=lambda pair: pair[0])
        label = _leg_label(weakest[1])
        base["trim_suggested_leg"] = label
        base["trim_raised_chance_pct"] = raised
        base["trim_warning"] = (
            "Trim warning: removing %s raises the full slip win "
            "chance to %s percent." % (label, fmt_pct(raised)))
    return base


def bg02_lines(slip, fields=None, longest_no_trim=False):
    """Shipped-text lines for one coded slip."""
    fields = fields if fields is not None else bg02_fields(slip)
    if fields.get("bg02_status") != "ok":
        return []
    lines = ["Full slip win chance: %s percent (all legs win)."
             % fmt_pct(fields["full_slip_win_chance_pct"])]
    if fields.get("trim_warning"):
        lines.append(fields["trim_warning"])
    elif longest_no_trim:
        lines.append("Trim check: no trim suggested for this slip.")
    return lines


def stamp_slips(slips):
    """Stamp BG-02 fields onto every slip in place. Returns slips."""
    for slip in slips or []:
        if isinstance(slip, dict):
            slip.update(bg02_fields(slip))
    return slips


def _coded_slip_names(codes_doc):
    names = set()
    if isinstance(codes_doc, dict):
        codes = codes_doc.get("codes")
        if isinstance(codes, dict):
            names.update(n for n, c in codes.items()
                         if isinstance(c, str) and c.strip())
        for entry in codes_doc.get("slips") or []:
            if isinstance(entry, dict) and entry.get("code"):
                for key in ("display_name", "category", "name"):
                    if entry.get(key):
                        names.add(entry[key])
    return names


def bg02_block(slips, coded_names):
    """The BG-02 text block for report.md and the main-chat text.

    Every coded slip carries its labelled chance line. When no
    coded slip qualifies for a trim, the longest coded slip
    carries the Trim check line, so proof does not depend on luck.
    """
    coded = []
    for slip in slips or []:
        if not isinstance(slip, dict) or not slip.get("legs"):
            continue
        if coded_names and slip.get("name") not in coded_names \
                and slip.get("category") not in coded_names:
            continue
        coded.append(slip)
    if not coded:
        return None
    fields = {id(s): bg02_fields(s) for s in coded}
    any_trim = any(f.get("trim_warning") for f in fields.values())
    longest = max(coded, key=lambda s: len(s.get("legs") or []))
    lines = [BG02_MARKER, ""]
    for slip in coded:
        slip_lines = bg02_lines(
            slip, fields[id(slip)],
            longest_no_trim=(not any_trim and slip is longest))
        if not slip_lines:
            lines.append("- %s: full slip win chance unavailable "
                         "(%s)." % (slip.get("name"),
                                    fields[id(slip)].get("bg02_reason")))
            continue
        lines.append("- %s: %s" % (slip.get("name"), slip_lines[0]))
        for extra in slip_lines[1:]:
            lines.append("  %s" % extra)
    return "\n".join(lines) + "\n"


def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _write_json(path, doc):
    """Write a JSON doc through an exclusive temp inode, then replace.

    A crash mid-write never leaves a half-written verdicts or slips
    file behind, and a fixed temp name could be planted as a hardlink
    or symlink and written through, so the temp file is created
    exclusively in the target folder, flushed and fsynced, given the
    existing file mode with special bits masked (0o644 for a new file
    or a symlink target), then moved over the target with os.replace.
    The byte format is unchanged. A failure removes only this temp,
    keeps the old target, and re-raises under the existing contract.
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
            dir=folder, prefix=".tomorrow-close-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(doc, f)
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


def stamp_run_dir(run_dir):
    """Stamp verdicts, slips and shipped text in a run folder.

    Returns a summary dict. Missing files are named in the summary,
    never invented. Text files that do not exist yet are skipped:
    the cron step re-runs this after the main-chat text is written.
    """
    summary = {"verdicts_stamped": 0, "pivots": 0, "slips_stamped": 0,
               "text_files": [], "missing": []}
    try:
        generation_id = board_generation.resolve_from_files(
            run_dir, ("verdicts.json", "slips.json", "codes.json"))
    except board_generation.GenerationConflict as exc:
        generation_id = None
        summary["generation_conflict"] = str(exc)
    if generation_id:
        summary["generation_id"] = generation_id
    verdicts_path = os.path.join(run_dir, "verdicts.json")
    if os.path.exists(verdicts_path):
        doc = _load_json(verdicts_path)
        vs = doc.get("verdicts") if isinstance(doc, dict) else doc
        if isinstance(vs, list):
            before = json.dumps(doc, sort_keys=True)
            if generation_id and isinstance(doc, dict):
                board_generation.stamp_document(doc, generation_id)
            summary["pivots"] = normalize_verdicts(vs)
            summary["verdicts_stamped"] = len(vs)
            # Write only on a real change: verdicts.json is hashed
            # by the all-fixtures determinism manifest, so a
            # formatting-only rewrite would break check 9.
            if json.dumps(doc, sort_keys=True) != before:
                _write_json(verdicts_path, doc)
                summary["verdicts_rewritten"] = True
    else:
        summary["missing"].append("verdicts.json")
    slips = []
    slips_path = os.path.join(run_dir, "slips.json")
    if os.path.exists(slips_path):
        doc = _load_json(slips_path)
        slips = doc.get("slips") if isinstance(doc, dict) else doc
        if isinstance(slips, list):
            before = json.dumps(doc, sort_keys=True)
            if generation_id and isinstance(doc, dict):
                board_generation.stamp_document(doc, generation_id)
            stamp_slips(slips)
            summary["slips_stamped"] = len(slips)
            if json.dumps(doc, sort_keys=True) != before:
                _write_json(slips_path, doc)
                summary["slips_rewritten"] = True
    else:
        summary["missing"].append("slips.json")
    coded_names = set()
    codes_path = os.path.join(run_dir, "codes.json")
    if os.path.exists(codes_path):
        coded_names = _coded_slip_names(_load_json(codes_path))
    block = bg02_block(slips, coded_names)
    if block:
        for name in ("report.md", "main_chat_board_delivery.txt"):
            path = os.path.join(run_dir, name)
            if not os.path.exists(path):
                summary["missing"].append(name)
                continue
            with open(path, encoding="utf-8") as f:
                text = f.read()
            if BG02_MARKER in text:
                text = text.split(BG02_MARKER)[0].rstrip() + "\n"
            with open(path, "w", encoding="utf-8") as f:
                f.write(text.rstrip() + "\n\n" + block)
            summary["text_files"].append(name)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    stamp = sub.add_parser("stamp")
    stamp.add_argument("--run-dir", required=True)
    args = parser.parse_args(argv)
    if args.command == "stamp":
        summary = stamp_run_dir(args.run_dir)
        print(json.dumps(summary, sort_keys=True))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
