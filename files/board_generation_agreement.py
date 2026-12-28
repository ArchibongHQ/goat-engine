#!/usr/bin/env python3
"""One generation agreement for every governing board record.

The 25 December 2026 board produced governing records that did
not all judge the same frozen board bytes. A validator pass, a
release pass or an acceptance pass on an older generation is
diagnostic only. It is never booking authority for a newer
board.

This module is read only. It does not build a board, book a
slip, send a message or change a record. A producer stamps
each governing record with the generation identity, the board
fingerprint, the exact artefact hashes, the code head and the
board counts. Stamping refuses to launder a record already
stamped for another generation, other bytes, another code head
or other counts. This assessor then proves that the validator,
Arbiter verifier, self-check, checklist, release, coverage,
acceptance and sequencer records all judged the same verdict,
slip, report and quality control bytes, and that each record
passes under its own meaning.

A clean agreement is still not permission to book. Peter gate
rulings, the exact head suite, booking journal proof, reload
proof and delivery receipts remain separate gates.
"""
import copy
import datetime
import hashlib
import json
import re


REQUIRED_ARTEFACTS = (
    "verdicts", "slips", "report", "quality_control")
REQUIRED_RECORDS = (
    "validator", "arbiter_verifier", "self_check", "checklist",
    "release", "coverage", "acceptance", "sequencer")
COUNT_KEYS = (
    "fixture_count", "selection_count", "slip_category_count",
    "leg_entries")
PASS_WORDS = frozenset(("pass", "passed", "ok", "green"))
SELF_CHECK_PASS_WORDS = frozenset(
    ("PASS", "PASS_LABELLED", "PASS_WITH_SWAPS"))
RELEASE_CHECKS = frozenset((
    "board_content", "board_completeness", "reconciliation",
    "cutoff", "freshness", "audit_completeness",
    "zero_threshold_violating_slip_legs", "arbiter_promotion",
    "funnel_census", "aimode_consumption_census"))
CHECKLIST_STATUSES = frozenset(
    ("PASS", "FAIL", "WARN", "PENDING", "N/A"))
# Twenty-six active categories: the twenty-one approved slips
# plus the five Best 40 categories Peter added 28 Dec 2026.
# A board missing any row, Best 40 included, cannot be stamped.
ACTIVE_CATEGORIES = frozenset((
    "three_odds", "lottery_ticket", "steady_2", "steady_5",
    "bold_10", "bold_20", "long_50", "long_100",
    "banker_treble", "single_pick", "singles_basket",
    "goal_rush", "corners_10", "three_odds_enhanced",
    "halves_10", "value_picks", "clean_sheet", "ev_plus_six",
    "xg_10", "nonsenior", "overnight",
    "oracle_best_40", "goat_best_40", "oracle_goat_best_40",
    "agreement_best_40", "arbiter_best_40"))
ACCEPTANCE_STAGES = frozenset((
    "acquisition", "arbiter", "verifier", "slips",
    "validator_checklist", "release", "suite", "booking_reload",
    "postbooking", "report", "data"))
STAMP_FIELDS = (
    "generation_id", "generation_fingerprint", "artefact_sha256",
    "code_head")


def _is_bytes(value):
    return isinstance(value, (bytes, bytearray, memoryview))


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _is_zero(value):
    return _is_int(value) and value == 0


def _contradicts_pass(record):
    for field in ("withheld", "blocked"):
        if field in record and record[field] not in (False, None):
            return True
    for field in ("passed", "ok", "healthy"):
        if field in record and record[field] is not True:
            return True
    return False


def artefact_hashes(artefacts):
    """Exact hashes for the four governing artefacts.

    Missing, extra or non-byte artefacts raise a named error.
    A caller must never stamp a record from a partial board.
    """
    if not isinstance(artefacts, dict):
        raise ValueError("board artefacts must be an object")
    names = set(artefacts)
    required = set(REQUIRED_ARTEFACTS)
    if names != required:
        raise ValueError(
            "board artefacts must be exactly %s, beside %s"
            % (", ".join(REQUIRED_ARTEFACTS),
               ", ".join(sorted(names)) or "none"))
    hashes = {}
    for name in REQUIRED_ARTEFACTS:
        value = artefacts[name]
        if not _is_bytes(value) or not bytes(value):
            raise ValueError(
                "board artefact %s must be nonempty exact bytes" % name)
        hashes[name] = hashlib.sha256(bytes(value)).hexdigest()
    return hashes


def board_fingerprint(generation_id, hashes):
    """Fingerprint bound to generation and every artefact hash."""
    if not str(generation_id or "").strip():
        raise ValueError("board generation identity is missing")
    if not isinstance(hashes, dict) or set(hashes) != set(
            REQUIRED_ARTEFACTS):
        raise ValueError(
            "board fingerprint needs every artefact hash")
    payload = {
        "generation_id": str(generation_id),
        "artefact_sha256": {
            name: str(hashes[name]) for name in REQUIRED_ARTEFACTS},
    }
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _parse_documents(artefacts, failures):
    try:
        return {
            name: json.loads(bytes(artefacts[name]).decode("utf-8"))
            for name in ("verdicts", "slips", "quality_control")}
    except (KeyError, TypeError, UnicodeDecodeError,
            json.JSONDecodeError) as exc:
        failures.append(
            "board verdict, slip or quality control bytes cannot be "
            "read as records: %s" % exc)
        return None


def _nested_generation_failures(row, generation):
    failures = []
    identity = str(row.get("eventId") or row.get("event_id")
                   or "unknown")
    nested = []
    for field in ("arbiter", "final_pick", "arbiter_final_pick"):
        value = row.get(field)
        if isinstance(value, dict):
            nested.append((field, value))
    cover = row.get("double_chance_cover") or row.get(
        "dc_cover_stamp")
    if isinstance(cover, dict):
        nested.append(("double_chance_cover", cover))
    for field, value in nested:
        if "generation_id" in value and value.get(
                "generation_id") != generation:
            failures.append(
                "board verdict row %s nested %s generation identity "
                "does not equal this generation; regenerate the board "
                "instead of restamping old rows" % (identity, field))
    final = None
    arbiter = row.get("arbiter")
    if isinstance(arbiter, dict):
        final = arbiter.get("final_pick")
    if isinstance(final, dict):
        if str(final.get("event_id") or "") != identity \
                or final.get("market") != row.get("market") \
                or str(final.get("specifier") or "") != str(
                    row.get("specifier") or "") \
                or final.get("outcome") != row.get("outcome") \
                or final.get("odds") != row.get("odds") \
                or final.get("odds_snapshot_id") != row.get(
                    "odds_snapshot_id"):
            failures.append(
                "board verdict row %s Arbiter final pick identity "
                "does not exactly bind the selection row" % identity)
    market = str(row.get("market") or "").lower()
    if "double chance" in market:
        if not isinstance(cover, dict) \
                or cover.get("binding") != (
                    "board_generation_and_snapshot") \
                or cover.get("generation_id") != generation \
                or str(cover.get("event_id") or "") != identity \
                or cover.get("market") != row.get("market") \
                or str(cover.get("specifier") or "") != str(
                    row.get("specifier") or "") \
                or cover.get("outcome") != row.get("outcome") \
                or cover.get("snapshot_id") != row.get(
                    "odds_snapshot_id") \
                or cover.get("odds") != row.get("odds") \
                or (isinstance(final, dict) and cover.get("source")
                    != final.get("odds_source")):
            failures.append(
                "board Double Chance row %s does not carry the bound "
                "generation cover stamp for this generation; "
                "regenerate the board instead of restamping old rows"
                % identity)
    return failures


def _derived_counts(artefacts, generation, hashes, failures,
                    expected_head=None, run_date=None):
    documents = _parse_documents(artefacts, failures)
    if documents is None:
        return None
    verdicts = documents["verdicts"]
    slips = documents["slips"]
    quality = documents["quality_control"]
    for name, document in (("verdict", verdicts), ("slip", slips)):
        if not isinstance(document, dict) or document.get(
                "generation_id") != generation:
            failures.append(
                "board %s envelope generation identity does not equal "
                "this generation; regenerate the board instead of "
                "restamping old bytes" % name)
    verdict_rows = verdicts.get("verdicts") if isinstance(
        verdicts, dict) else None
    slip_rows = slips.get("slips") if isinstance(slips, dict) else None
    if not isinstance(verdict_rows, list) or not verdict_rows \
            or not isinstance(slip_rows, list) or not slip_rows:
        failures.append(
            "board verdict and slip bytes do not carry nonempty row "
            "lists")
        return None
    if any(not isinstance(row, dict) for row in verdict_rows) or any(
            not isinstance(row, dict) for row in slip_rows):
        failures.append("board verdict or slip rows are malformed")
        return None

    fixture_ids = []
    selection_ids = set()
    for row in verdict_rows:
        identity = row.get("eventId") or row.get("event_id")
        if not identity:
            failures.append("board verdict row has no fixture identity")
            continue
        fixture_ids.append(str(identity))
        if str(row.get("verdict") or "").upper() == "SELECTION":
            selection_ids.add(str(identity))
            if row.get("arbiter_final") is not True:
                failures.append(
                    "board selection row %s does not carry the "
                    "explicit Arbiter final flag; regenerate the board "
                    "instead of restamping old rows" % identity)
        if row.get("generation_id") != generation:
            failures.append(
                "board verdict row %s generation identity does not "
                "equal this generation; regenerate the board instead "
                "of restamping old rows" % identity)
        failures.extend(_nested_generation_failures(row, generation))
    if len(fixture_ids) != len(set(fixture_ids)):
        failures.append("board verdict fixture identities are duplicated")
    universe = verdicts.get("fixture_universe") or verdicts.get(
        "fixture_universe_event_ids")
    if not isinstance(universe, list) \
            or [str(value) for value in universe] != fixture_ids:
        failures.append(
            "board fixture universe does not exactly equal the verdict "
            "fixture identities in order")

    categories = []
    leg_entries = 0
    for slip in slip_rows:
        category = slip.get("category") or slip.get("name")
        if not category:
            failures.append("board slip row has no category identity")
            continue
        categories.append(str(category))
        legs = slip.get("legs")
        if not isinstance(legs, list) or any(
                not isinstance(leg, dict) for leg in legs):
            failures.append(
                "board slip %s legs are malformed" % category)
            continue
        leg_ids = []
        rows_by_id = {
            str(row.get("eventId") or row.get("event_id")): row
            for row in verdict_rows}
        for leg in legs:
            identity = leg.get("eventId") or leg.get("event_id")
            if not identity or str(identity) not in selection_ids:
                failures.append(
                    "board slip %s leg %r does not name a selection "
                    "row in the same verdict bytes"
                    % (category, identity))
                continue
            leg_ids.append(str(identity))
            if "generation_id" in leg and leg.get(
                    "generation_id") != generation:
                failures.append(
                    "board slip %s leg %s generation identity does "
                    "not equal this generation" % (category, identity))
            row = rows_by_id[str(identity)]
            exact = (
                leg.get("market") == row.get("market")
                and str(leg.get("specifier") or "")
                == str(row.get("specifier") or "")
                and leg.get("outcome") == row.get("outcome"))
            audit = ((leg.get("goal_verifier") or {})
                     .get("evidence_audit") or {})
            bound_alternative = bool(leg.get("alt_reason")) and (
                audit.get("audited_market") == leg.get("market")
                and str(audit.get("audited_specifier") or "")
                == str(leg.get("specifier") or "")
                and audit.get("audited_outcome") == leg.get("outcome"))
            if not exact and not bound_alternative:
                failures.append(
                    "board slip %s leg %s is neither the exact "
                    "Arbiter final selection nor a bound alternative "
                    "with a recorded reason" % (category, identity))
        if len(leg_ids) != len(set(leg_ids)):
            failures.append(
                "board slip %s repeats a fixture leg inside one "
                "category" % category)
        leg_entries += len(legs)
    if len(categories) != len(set(categories)):
        failures.append("board slip categories are duplicated")

    if not selection_ids:
        failures.append(
            "board generation carries no Arbiter final selections")
    if leg_entries == 0:
        failures.append("board generation carries no slip leg entries")
    if set(categories) != set(ACTIVE_CATEGORIES):
        failures.append(
            "board slip categories are not exactly the active "
            "twenty-six categories")
    counts = {
        "fixture_count": len(verdict_rows),
        "selection_count": len(selection_ids),
        "slip_category_count": len(slip_rows),
        "leg_entries": leg_entries,
    }
    expected_quality_hashes = {
        name: hashes[name] for name in ("verdicts", "slips", "report")}
    quality_counts = quality.get("counts") if isinstance(
        quality, dict) else None
    if not isinstance(quality, dict) \
            or str(quality.get("status") or "").strip().lower() \
            not in PASS_WORDS \
            or quality.get("generation_id") != generation \
            or quality.get("artefact_sha256") != expected_quality_hashes \
            or _failure_list(quality) \
            or _contradicts_pass(quality) \
            or quality.get("withheld") is not False \
            or quality.get("blocked") is not False \
            or not isinstance(quality_counts, dict) \
            or any(quality_counts.get(key) != counts[key]
                   or not _is_int(quality_counts.get(key))
                   for key in COUNT_KEYS) \
            or (expected_head is not None
                and quality.get("code_head") != expected_head) \
            or (run_date is not None
                and quality.get("run_date") != run_date):
        failures.append(
            "quality control content does not pass for this "
            "generation, run date, code head, board counts and exact "
            "verdict, slip and report bytes")
    report = bytes(artefacts["report"]).decode("utf-8", "replace")
    marker = re.search(
        r'<meta\s+name=["\']board-generation["\']\s+content=["\']'
        r'([^"\']+)["\']', report, re.IGNORECASE)
    if marker is None or marker.group(1) != generation:
        failures.append(
            "report bytes do not carry this generation identity in "
            "the board generation metadata field; regenerate the "
            "report instead of restamping old bytes")
    if len(report.strip()) < 200 or "<main" not in report.lower():
        failures.append(
            "report bytes carry no reader board content beyond the "
            "generation marker")
    for row in verdict_rows:
        if "double chance" in str(row.get("market") or "").lower():
            note = ((row.get("double_chance_cover") or {})
                    .get("missing_split_note"))
            if note and str(note) not in report:
                failures.append(
                    "report bytes do not print the Double Chance "
                    "missing split sentence for fixture %s"
                    % (row.get("eventId") or row.get("event_id")))
    counts["categories"] = categories
    counts["unique_leg_fixtures"] = len({
        str(leg.get("eventId") or leg.get("event_id"))
        for slip in slip_rows for leg in slip.get("legs") or []
        if isinstance(leg, dict)})
    counts["filled_categories"] = sum(
        1 for slip in slip_rows if slip.get("legs"))
    return counts


def stamp_record(record, *, generation_id, artefacts, code_head,
                 run_date, counts=None):
    """Return a stamped copy of one governing record.

    The source record is never changed. Board counts are derived
    from the artefacts, never trusted from the caller. A record
    already stamped for another generation, other bytes, another
    code head or other board counts is refused, so restamping can
    never launder an old governing record onto a fresh board.
    Other counts the record already carries, such as self-check
    swap counts beside the board counts, are kept.
    """
    if not isinstance(record, dict):
        raise ValueError("governing record must be an object")
    generation = str(generation_id or "").strip()
    if not generation:
        raise ValueError("board generation identity is missing")
    if not str(code_head or "").strip():
        raise ValueError("governing record code head is missing")
    hashes = artefact_hashes(artefacts)
    failures = []
    date_text = str(run_date or "").strip()
    try:
        datetime.date.fromisoformat(date_text)
    except ValueError:
        raise ValueError(
            "run date %r is not a real calendar date" % run_date)
    derived = _derived_counts(
        artefacts, generation, hashes, failures,
        expected_head=str(code_head), run_date=date_text)
    if derived is None or failures:
        raise ValueError(
            "board artefacts cannot be stamped: %s"
            % "; ".join(failures or ["derived counts unavailable"]))
    stamp = {
        "generation_id": generation,
        "generation_fingerprint": board_fingerprint(
            generation, hashes),
        "artefact_sha256": hashes,
        "code_head": str(code_head),
    }
    for field in STAMP_FIELDS:
        if field in record and record[field] != stamp[field]:
            raise ValueError(
                "governing record already carries a different %s; "
                "regenerate the record instead of restamping it"
                % field)
    existing = record.get("counts")
    if existing is not None and not isinstance(existing, dict):
        raise ValueError("governing record counts must be an object")
    merged = dict(existing) if isinstance(existing, dict) else {}
    for key in COUNT_KEYS:
        if key in merged and merged[key] != derived[key]:
            raise ValueError(
                "governing record already carries a different %s; "
                "regenerate the record instead of restamping it" % key)
    if counts is not None:
        if not isinstance(counts, dict):
            raise ValueError("governing record counts must be an object")
        for key in COUNT_KEYS:
            if key in counts and counts[key] != derived[key]:
                raise ValueError(
                    "supplied %s does not equal the count derived "
                    "from the board bytes" % key)
        merged.update(copy.deepcopy(counts))
    merged.update({key: derived[key] for key in COUNT_KEYS})
    stamped = copy.deepcopy(record)
    stamped.update(stamp)
    stamped["counts"] = merged
    return stamped


def _failure_list(record):
    failures = record.get("failures")
    if failures is None:
        return []
    if isinstance(failures, list):
        return failures
    return [failures]


def _status_passes(record):
    return str(record.get("status") or "").strip().lower() \
        in PASS_WORDS


def _validator_failures(record, warnings):
    for warning in record.get("warnings") or []:
        if warning:
            warnings.append("validator warning: %s" % warning)
    checks = record.get("checks")
    nested_failed = []
    if isinstance(checks, dict):
        nested_failed = [name for name, check in checks.items()
                         if not isinstance(check, dict)
                         or check.get("passed") is not True
                         or check.get("failures") not in ([], None)]
    elif checks is not None:
        nested_failed = ["malformed checks"]
    if not _is_zero(record.get("exit_code")) \
            or _failure_list(record) or not _status_passes(record) \
            or record.get("withheld") is not False \
            or record.get("failed_checks") not in (None, []) \
            or nested_failed or _contradicts_pass(record):
        return ["validator did not pass on this generation"]
    return []


def _verifier_failures(record, derived_counts, warnings):
    for warning in record.get("warnings") or []:
        if isinstance(warning, dict):
            warnings.append(
                "arbiter_verifier warning %s: %s"
                % (warning.get("code") or "unnamed_warning",
                   warning.get("detail") or "no detail recorded"))
        elif warning:
            warnings.append("arbiter_verifier warning: %s" % warning)
    failures = []
    if record.get("ok") is not True \
            or record.get("withheld") is not False \
            or record.get("booking_allowed") is not True \
            or _failure_list(record) or _contradicts_pass(record):
        failures.append(
            "arbiter_verifier did not pass on this generation")
    if derived_counts is not None:
        internal = record.get("counts") if isinstance(
            record.get("counts"), dict) else {}
        expected = {
            "fixtures": derived_counts["fixture_count"],
            "selections": derived_counts["selection_count"],
            "categories": derived_counts["slip_category_count"],
            "booked_entries": derived_counts["leg_entries"],
        }
        for key, value in expected.items():
            if internal.get(key) != value or not _is_int(
                    internal.get(key)):
                failures.append(
                    "arbiter_verifier internal count %s is %r beside "
                    "board count %d" % (key, internal.get(key), value))
        empty = internal.get("empty_categories")
        if not _is_int(empty) or empty < 0 or empty > derived_counts[
                "slip_category_count"]:
            failures.append(
                "arbiter_verifier empty category count does not "
                "reconcile with the slip bytes")
        unique = internal.get("unique_booked")
        if not _is_int(unique) or unique < 0 \
                or unique > derived_counts["selection_count"] \
                or unique != derived_counts.get(
                    "unique_leg_fixtures") \
                or record.get("unique_fixture_count") != unique:
            failures.append(
                "arbiter_verifier unique booked fixture count does "
                "not reconcile with the verdict bytes")
        extra = {
            "no_bets": derived_counts["fixture_count"]
            - derived_counts["selection_count"],
            "arbiter_finals": derived_counts["selection_count"],
            "empty_categories": derived_counts[
                "slip_category_count"]
            - derived_counts.get("filled_categories", -1),
        }
        for key, value in extra.items():
            if internal.get(key) != value or not _is_int(
                    internal.get(key)):
                failures.append(
                    "arbiter_verifier internal count %s is %r beside "
                    "board count %d" % (key, internal.get(key), value))
        for key in ("pool", "eligible"):
            value = internal.get(key)
            if not _is_int(value) or value < 0 or value > \
                    derived_counts["selection_count"]:
                failures.append(
                    "arbiter_verifier internal count %s does not "
                    "reconcile with the selection rows" % key)
        repetition_entries = internal.get("repetition_entries")
        repetition_unique = internal.get("repetition_unique")
        repetition_ratio = internal.get("repetition_ratio")
        if not _is_int(repetition_entries) \
                or not _is_int(repetition_unique) \
                or repetition_entries < 0 \
                or repetition_unique < 0 \
                or repetition_unique > repetition_entries \
                or not isinstance(repetition_ratio, (int, float)) \
                or isinstance(repetition_ratio, bool) \
                or abs(float(repetition_ratio) - (
                    repetition_entries / repetition_unique
                    if repetition_unique else 0.0)) > 0.001:
            failures.append(
                "arbiter_verifier repetition counts do not "
                "reconcile with each other")
        if record.get("identical_leg_set_groups") not in (None, []):
            failures.append(
                "arbiter_verifier records identical leg set groups "
                "beside a passing agreement")
        fix_dispatch = record.get("fix_dispatch")
        if isinstance(fix_dispatch, dict) and any(
                fix_dispatch.get(key) for key in (
                    "failures", "blocking", "required", "dispatch")):
            failures.append(
                "arbiter_verifier fix dispatch records required "
                "work beside a passing agreement")
    return failures


def _self_check_failures(record, derived_counts, warnings):
    counts = record.get("counts") if isinstance(
        record.get("counts"), dict) else {}
    labels = counts.get("labels")
    corrections = counts.get("corrections")
    swaps = counts.get("swaps_shipped")
    if _is_int(labels) and labels:
        warnings.append(
            "self_check carries %s labelled leg or legs; labels stay "
            "printed and never become a clean board claim" % labels)
    failures = []
    if not _is_zero(record.get("exit_code")) \
            or _failure_list(record) or _contradicts_pass(record) \
            or ("status" in record and not _status_passes(record)) \
            or not _is_int(swaps) or swaps != 0 \
            or not _is_int(labels) or labels < 0 \
            or not _is_int(corrections) or corrections < 0:
        failures.append(
            "self_check did not pass with zero shipped swaps on this "
            "generation")
    verdict = str(record.get("verdict") or "")
    if verdict not in SELF_CHECK_PASS_WORDS:
        failures.append(
            "self_check verdict word does not pass on this generation")
    elif _is_int(labels) and _is_int(corrections):
        if corrections:
            expected = "PASS_WITH_SWAPS"
        elif labels:
            expected = "PASS_LABELLED"
        else:
            expected = "PASS"
        if verdict != expected:
            failures.append(
                "self_check verdict word %s does not equal %s derived "
                "from its correction and label counts"
                % (verdict, expected))
    composition = record.get("support_composition")
    if not isinstance(composition, dict):
        failures.append(
            "self_check support composition is missing, so leg "
            "support agreement is unproven")
    elif derived_counts is not None:
        total = 0
        missing = 0
        mismatch = 0
        labelled = 0
        malformed = set(composition) != set(
            derived_counts.get("categories") or [])
        for slip_counts in composition.values():
            keys = ("legs", "supported", "weakly_supported",
                    "unverifiable", "not_supported",
                    "missing_verdict", "leg_mismatch")
            if not isinstance(slip_counts, dict) or any(
                    not _is_int(slip_counts.get(key))
                    or slip_counts.get(key) < 0 for key in keys):
                malformed = True
                continue
            if slip_counts["supported"] \
                    + slip_counts["weakly_supported"] \
                    + slip_counts["unverifiable"] \
                    + slip_counts["not_supported"] \
                    != slip_counts["legs"]:
                malformed = True
            total += slip_counts["legs"]
            missing += slip_counts["missing_verdict"]
            mismatch += slip_counts["leg_mismatch"]
            labelled += slip_counts["weakly_supported"] \
                + slip_counts["unverifiable"] \
                + slip_counts["not_supported"]
        if malformed or total != derived_counts["leg_entries"] \
                or missing != 0 or mismatch != 0 \
                or labelled != labels:
            failures.append(
                "self_check support composition does not reconcile "
                "with the slip leg entries in this generation")
    return failures


def _checklist_failures(record, self_check_verdict, warnings,
                        hashes, derived_counts):
    final_gate = record.get("final_gate")
    items = record.get("items")
    failures = []
    if not _is_zero(record.get("validator_exit")) \
            or ("status" in record and not _status_passes(record)) \
            or _contradicts_pass(record) \
            or not isinstance(final_gate, dict) \
            or final_gate.get("final") is not True \
            or final_gate.get("blocked") is not False \
            or not isinstance(items, list) or not items:
        return ["checklist did not pass on this generation"]
    if self_check_verdict and record.get(
            "verifier_result") != self_check_verdict:
        failures.append(
            "checklist verifier result does not equal the self-check "
            "verdict word on this generation")
    fingerprint = record.get("board_fingerprint")
    if fingerprint is not None:
        if not isinstance(fingerprint, dict):
            failures.append(
                "checklist board fingerprint record is malformed")
        else:
            for name in ("verdicts", "slips"):
                entry = fingerprint.get(name)
                if entry is not None and (
                        not isinstance(entry, dict)
                        or entry.get("sha256") != hashes.get(name)):
                    failures.append(
                        "checklist board fingerprint %s hash does "
                        "not equal this generation bytes" % name)
            if derived_counts is not None:
                if fingerprint.get("verdicts_count") not in (
                        None, derived_counts["fixture_count"]) \
                        or fingerprint.get("slips_count") not in (
                            None, derived_counts["leg_entries"]):
                    failures.append(
                        "checklist board fingerprint counts do not "
                        "reconcile with this generation")
    nonblocking = final_gate.get("nonblocking_fails")
    if not isinstance(nonblocking, list) or any(
            not isinstance(value, str) for value in nonblocking):
        return failures + ["checklist did not pass on this generation"]
    actual_nonblocking = []
    seen_ids = set()
    tally = {status: 0 for status in CHECKLIST_STATUSES}
    for item in items:
        if not isinstance(item, dict) or not item.get("id") \
                or item.get("status") not in CHECKLIST_STATUSES \
                or not isinstance(item.get("blocking"), bool):
            failures.append(
                "checklist item is malformed or carries an unknown "
                "status on this generation")
            continue
        identity = str(item["id"])
        if identity in seen_ids:
            failures.append(
                "checklist item identity %s is duplicated" % identity)
        seen_ids.add(identity)
        tally[item["status"]] += 1
        if item.get("status") == "FAIL":
            if item.get("blocking") is True:
                failures.append(
                    "checklist blocking failure %s remains" % identity)
            else:
                actual_nonblocking.append(identity)
                if identity.startswith("funnel"):
                    failures.append(
                        "checklist funnel failure %s can never ship"
                        % identity)
        if item.get("status") in ("WARN", "PENDING", "N/A"):
            warnings.append(
                "checklist item %s status %s stays named and is not "
                "a clean checklist claim" % (identity, item["status"]))
            if item.get("blocking") is True and item.get(
                    "status") == "WARN" and not str(
                        item.get("evidence") or "").strip():
                failures.append(
                    "checklist blocking warning %s carries no "
                    "recorded reason" % identity)
        if item.get("status") == "PENDING" and item.get(
                "blocking") is True and identity not in (
                    "rep-deliver", "wa-deliver"):
            failures.append(
                "checklist blocking pending item %s remains"
                % identity)
    summary = record.get("summary")
    if not isinstance(summary, dict) or any(
            summary.get(status) != tally[status]
            for status in CHECKLIST_STATUSES):
        failures.append(
            "checklist summary tally does not reconcile with its "
            "items")
    if sorted(actual_nonblocking) != sorted(nonblocking):
        failures.append(
            "checklist non-blocking failure list does not exactly "
            "equal its non-blocking failed items")
    ship_reason = final_gate.get("ship_with_fail_reason")
    if ship_reason is None:
        ship_reason = record.get("ship_with_fail_reason")
    if actual_nonblocking and not str(ship_reason or "").strip() \
            and set(actual_nonblocking) != {"rep-fixtures"}:
        failures.append(
            "checklist non-blocking failures carry no recorded ship "
            "with fail reason and are not the one named house "
            "exception")
    if bool(actual_nonblocking) != bool(final_gate.get(
            "shipped_with_fail_disclosure")):
        failures.append(
            "checklist shipped with fail disclosure does not "
            "reconcile with its non-blocking failures")
    return failures


def _release_failures(record, derived_counts):
    failures = []
    if record.get("passed") is not True \
            or record.get("withheld") is not False \
            or _contradicts_pass(record) or _failure_list(record):
        failures.append("release did not pass on this generation")
    checks = record.get("checks")
    if not isinstance(checks, dict) \
            or set(checks) != set(RELEASE_CHECKS):
        failures.append(
            "release record does not carry exactly the ten named "
            "release checks")
        return failures
    failed = [name for name, check in checks.items()
              if not isinstance(check, dict)
              or check.get("passed") is not True
              or check.get("failures") not in ([], None)]
    if failed:
        failures.append(
            "release did not pass on this generation; failed or "
            "incomplete checks are %s" % ", ".join(sorted(failed)))
    if record.get("withheld_page") not in (None, ""):
        failures.append(
            "release record carries withheld page text beside a "
            "passing release")
    summary = record.get("release_gates")
    if not isinstance(summary, dict) or not summary or any(
            value is not True for value in summary.values()):
        failures.append(
            "release gate summary does not pass every named gate")
    diagnostics = record.get("diagnostics")
    if not isinstance(diagnostics, dict) \
            or diagnostics.get("exclusions") not in (None, []) \
            or diagnostics.get("quarantined") not in (None, []):
        failures.append(
            "release diagnostics record exclusions or quarantined "
            "legs beside a passing release")
    elif derived_counts is not None:
        counts = diagnostics.get("counts")
        expected = {
            "cards": derived_counts["fixture_count"],
            "slips": derived_counts["slip_category_count"],
            "unique_slip_fixtures": derived_counts.get(
                "unique_leg_fixtures"),
            "quarantined": 0,
        }
        if not isinstance(counts, dict) or any(
                counts.get(key) != value
                for key, value in expected.items()) \
                or not _is_int(counts.get("eligible_selections")) \
                or counts.get("eligible_selections") < 0 \
                or counts.get("eligible_selections") > \
                derived_counts["selection_count"]:
            failures.append(
                "release diagnostics counts do not reconcile with "
                "this generation")
    return failures


def _parse_time(value):
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed


def _coverage_failures(record, derived_counts, warnings):
    failures = []
    if ("status" in record and not _status_passes(record)) \
            or _contradicts_pass(record) or _failure_list(record):
        failures.append("coverage did not pass on this generation")
    total = record.get("fixtures_total")
    if derived_counts is not None and total != derived_counts[
            "fixture_count"]:
        failures.append(
            "coverage fixture total %r does not equal %d board fixtures"
            % (total, derived_counts["fixture_count"]))
    sources = record.get("sources")
    built_at = _parse_time(record.get("built_at_wat")
                           or record.get("built_at"))
    stale_after = record.get("stale_after_hours")
    if not _is_int(total) or total <= 0 \
            or not isinstance(sources, list) or not sources \
            or built_at is None \
            or not isinstance(stale_after, (int, float)) \
            or isinstance(stale_after, bool) \
            or stale_after <= 0 or stale_after > 48:
        failures.append("coverage record is malformed")
        return failures
    dead = []
    stale = []
    seen = set()
    for source in sources:
        if not isinstance(source, dict) or not source.get("name"):
            failures.append("coverage source row is malformed")
            continue
        name = str(source["name"])
        if name in seen:
            failures.append("coverage source %s is duplicated" % name)
        seen.add(name)
        covered = source.get("fixtures_covered")
        percent = source.get("coverage_percent")
        status = str(source.get("status") or "")
        rows = source.get("rows")
        error = source.get("error")
        fetched_at = _parse_time(source.get("fetched_at_wat")
                                 or source.get("fetched_at"))
        age_hours = source.get("age_hours")
        if not _is_int(covered) or covered < 0 or covered > total \
                or not isinstance(percent, (int, float)) \
                or isinstance(percent, bool) \
                or abs(float(percent) - covered * 100.0 / total) > 1e-9 \
                or status not in ("ok", "stale", "dead") \
                or not _is_int(rows) or rows < 0:
            failures.append(
                "coverage source %s does not reconcile" % name)
            continue
        if rows == 0 or covered == 0 or error:
            expected_status = "dead"
        elif fetched_at is None:
            expected_status = "stale"
        else:
            age = (built_at - fetched_at).total_seconds() / 3600.0
            if age < 0:
                failures.append(
                    "coverage source %s fetched time sits after the "
                    "built time" % name)
                continue
            if not isinstance(age_hours, (int, float)) \
                    or isinstance(age_hours, bool) \
                    or abs(float(age_hours) - age) > 0.02:
                failures.append(
                    "coverage source %s age does not reconcile with "
                    "its fetched and built times" % name)
                continue
            expected_status = "stale" if age > stale_after else "ok"
        if status != expected_status:
            failures.append(
                "coverage source %s status %s does not equal %s "
                "recomputed from rows, error and times"
                % (name, status, expected_status))
            continue
        if status == "dead":
            dead.append(name)
        elif status == "stale":
            stale.append(name)
    if record.get("dead_sources") != dead:
        failures.append(
            "coverage dead sources %r do not equal dead source rows %r"
            % (record.get("dead_sources"), dead))
    if record.get("stale_sources") != stale:
        failures.append(
            "coverage stale sources %r do not equal stale source rows %r"
            % (record.get("stale_sources"), stale))
    if not any("fixture" in name.lower()
               and "odds" in name.lower() for name in seen):
        failures.append(
            "coverage record carries no fixture and odds source")
    header = str(record.get("header") or "")
    if not header.startswith("Coverage: %d fixtures" % total):
        failures.append(
            "coverage header does not state the board fixture total")
    for name in dead + stale:
        if name not in header:
            failures.append(
                "coverage header hides %s source %s"
                % ("dead" if name in dead else "stale", name))
    if dead:
        warnings.append(
            "coverage dead sources stay named and are not a clean "
            "coverage claim: %s" % ", ".join(dead))
    if stale:
        warnings.append(
            "coverage stale sources stay named and are not a clean "
            "coverage claim: %s" % ", ".join(stale))
    return failures


def _acceptance_failures(record, derived_counts, warnings):
    failures = []
    for warning in record.get("warnings") or []:
        if warning:
            warnings.append("acceptance warning: %s" % warning)
    if record.get("passed") is not True or _failure_list(record) \
            or record.get("withheld") is not False \
            or _contradicts_pass(record):
        failures.append("acceptance did not pass on this generation")
    matrix = record.get("matrix")
    if not isinstance(matrix, dict) \
            or not ACCEPTANCE_STAGES.issubset(set(matrix)):
        failures.append(
            "acceptance stage matrix does not carry every "
            "pre-delivery stage")
    else:
        failed = []
        for name, stage in matrix.items():
            if isinstance(stage, str):
                if stage.upper() != "PASS":
                    failed.append(name)
            elif not isinstance(stage, dict) \
                    or str(stage.get("status") or "").upper() \
                    != "PASS" or stage.get("passed") is False \
                    or stage.get("failures") not in (None, []):
                failed.append(name)
        if failed:
            failures.append(
                "acceptance stage matrix carries failed stages: %s"
                % ", ".join(sorted(failed)))
    metrics = record.get("metrics")
    if derived_counts is not None:
        expected = {
            "fixtures": derived_counts["fixture_count"],
            "selections": derived_counts["selection_count"],
            "slip_categories": derived_counts["slip_category_count"],
            "support_leg_instances": derived_counts["leg_entries"],
        }
        if not isinstance(metrics, dict) or any(
                metrics.get(key) != value
                or not _is_int(metrics.get(key))
                for key, value in expected.items()):
            failures.append(
                "acceptance metrics do not reconcile with the board "
                "bytes in this generation")
        else:
            extra = {
                "no_bets": derived_counts["fixture_count"]
                - derived_counts["selection_count"],
                "arbiter_finals": derived_counts["selection_count"],
            }
            if any(metrics.get(key) != value
                   or not _is_int(metrics.get(key))
                   for key, value in extra.items()):
                failures.append(
                    "acceptance no bet and Arbiter final metrics do "
                    "not reconcile with the board bytes")
            coded = metrics.get("coded_categories")
            coded_core = metrics.get("coded_core_categories")
            unique_booked = metrics.get("unique_booked_fixtures")
            if not _is_int(coded) or coded < 0 or coded > \
                    derived_counts.get("filled_categories", -1) \
                    or not _is_int(coded_core) or coded_core < 0 \
                    or coded_core > coded \
                    or unique_booked != derived_counts.get(
                        "unique_leg_fixtures"):
                failures.append(
                    "acceptance coded category and unique booked "
                    "fixture metrics do not reconcile with the "
                    "board bytes")
            support = metrics.get("support_counts")
            if not isinstance(support, dict) \
                    or any(not _is_int(value) or value < 0
                           for value in support.values()) \
                    or sum(support.values()) > derived_counts[
                        "leg_entries"]:
                failures.append(
                    "acceptance support counts do not reconcile "
                    "with the slip leg entries")
    return failures


def _sequencer_failures(record, hashes, run_date):
    failures = []
    if not _status_passes(record) or _contradicts_pass(record) \
            or record.get("withheld") is not False \
            or _failure_list(record) \
            or not _is_zero(record.get("exit_code")) \
            or not _is_zero(record.get("require_exit_code")):
        failures.append("sequencer did not pass on this generation")
    if record.get("run_date") != run_date:
        failures.append(
            "sequencer run date %r does not equal %r"
            % (record.get("run_date"), run_date))
    expected = hashes.get("quality_control")
    if record.get("qc_sha256") != expected:
        failures.append(
            "sequencer quality control hash does not equal the "
            "quality control bytes in this generation")
    receipt = record.get("receipt")
    required = record.get("required_receipt")
    if not isinstance(receipt, dict) \
            or not isinstance(required, dict) \
            or receipt != required:
        failures.append(
            "sequencer gate and required receipts are missing or do "
            "not exactly agree")
        return failures
    written = _parse_time(receipt.get("written_wat"))
    if receipt.get("qc_sha256") != expected \
            or not str(receipt.get("qc_path") or "").strip() \
            or receipt.get("run_date") != run_date \
            or receipt.get("timezone") != "Africa/Lagos" \
            or written is None \
            or written.utcoffset() != datetime.timedelta(hours=1) \
            or written.date().isoformat() != run_date:
        failures.append(
            "sequencer receipt does not bind this generation quality "
            "control bytes, run date, Nigerian time zone and written "
            "time")
    return failures


def assess_generation_agreement(*, generation_id, artefacts, records,
                                expected_head, run_date):
    """Prove every governing record judged one frozen generation.

    The executing code head and run date are required. The
    result names every failure in full words. Warnings stay
    warnings: repetition, labels, dead sources and stale sources
    must stay printed, none becomes a clean board claim, and
    ``clean_passed`` is false whenever any warning remains.
    """
    failures = []
    warnings = []
    generation = str(generation_id or "").strip()
    head = str(expected_head or "").strip()
    date_text = str(run_date or "").strip()
    if not generation:
        failures.append("board generation identity is missing")
    if not head:
        failures.append("executing code head is missing")
    try:
        datetime.date.fromisoformat(date_text)
    except ValueError:
        failures.append(
            "run date %r is not a real calendar date" % run_date)
    try:
        hashes = artefact_hashes(artefacts)
    except ValueError as exc:
        return {
            "passed": False, "clean_passed": False,
            "failures": failures + [str(exc)], "warnings": [],
            "generation_id": generation,
            "generation_fingerprint": None,
            "artefact_sha256": {}, "counts": None, "records": {},
        }
    fingerprint = board_fingerprint(generation, hashes) \
        if generation else None
    derived_counts = _derived_counts(
        artefacts, generation, hashes, failures,
        expected_head=head or None, run_date=date_text or None)

    if not isinstance(records, dict):
        records = {}
        failures.append("governing records must be an object")
    for name in REQUIRED_RECORDS:
        if name not in records:
            failures.append("%s record is missing" % name)
    for name in sorted(set(records) - set(REQUIRED_RECORDS)):
        failures.append("unknown governing record %s is present" % name)
    self_check = records.get("self_check")
    self_check_verdict = str(self_check.get("verdict") or "") \
        if isinstance(self_check, dict) else ""

    record_results = {}
    for name in REQUIRED_RECORDS:
        record = records.get(name)
        record_failures = []
        if not isinstance(record, dict):
            if name in records:
                record_failures.append("%s record is malformed" % name)
            record_results[name] = {
                "passed": False, "failures": record_failures}
            failures.extend(record_failures)
            continue
        if record.get("generation_id") != generation:
            record_failures.append(
                "%s generation identity %r does not equal %r; the "
                "record judged another generation and is diagnostic "
                "only" % (name, record.get("generation_id"), generation))
        if record.get("generation_fingerprint") != fingerprint:
            record_failures.append(
                "%s generation fingerprint does not equal this "
                "generation fingerprint; the record judged "
                "different board bytes" % name)
        if record.get("artefact_sha256") != hashes:
            record_failures.append(
                "%s artefact hashes do not equal the exact verdict, "
                "slip, report and quality control bytes in this "
                "generation" % name)
        if record.get("code_head") != head:
            record_failures.append(
                "%s code head %r does not equal executing head %r"
                % (name, record.get("code_head"), head))
        counts = record.get("counts")
        if derived_counts is not None:
            if not isinstance(counts, dict):
                record_failures.append(
                    "%s counts are missing, so count agreement is "
                    "unproven" % name)
            else:
                for key in COUNT_KEYS:
                    if not _is_int(counts.get(key)) \
                            or counts.get(key) != derived_counts[key]:
                        record_failures.append(
                            "%s counts do not reconcile: %s is %r "
                            "beside board count %d"
                            % (name, key, counts.get(key),
                               derived_counts[key]))
        if name == "validator":
            record_failures.extend(_validator_failures(record, warnings))
        elif name == "arbiter_verifier":
            record_failures.extend(_verifier_failures(
                record, derived_counts, warnings))
        elif name == "self_check":
            record_failures.extend(_self_check_failures(
                record, derived_counts, warnings))
        elif name == "checklist":
            record_failures.extend(_checklist_failures(
                record, self_check_verdict, warnings, hashes,
                derived_counts))
        elif name == "release":
            record_failures.extend(_release_failures(record, derived_counts))
        elif name == "coverage":
            record_failures.extend(_coverage_failures(
                record, derived_counts, warnings))
        elif name == "acceptance":
            record_failures.extend(_acceptance_failures(
                record, derived_counts, warnings))
        elif name == "sequencer":
            record_failures.extend(_sequencer_failures(
                record, hashes, date_text))
        record_results[name] = {
            "passed": not record_failures,
            "failures": record_failures,
        }
        failures.extend(record_failures)

    passed = not failures
    return {
        "passed": passed,
        "clean_passed": passed and not warnings,
        "failures": failures,
        "warnings": warnings,
        "generation_id": generation,
        "generation_fingerprint": fingerprint,
        "artefact_sha256": hashes,
        "counts": derived_counts,
        "records": record_results,
    }
