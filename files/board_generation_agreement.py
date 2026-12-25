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
    ("PASS", "FAIL", "WARN", "PENDING", "NA", "SKIPPED"))
ACCEPTANCE_STAGES = frozenset((
    "acquisition", "arbiter", "verifier", "slips",
    "validator_checklist", "release", "suite", "booking_reload",
    "postbooking", "report", "data"))
STAMP_FIELDS = (
    "generation_id", "board_fingerprint", "artefact_sha256",
    "code_head")


def _is_bytes(value):
    return isinstance(value, (bytes, bytearray, memoryview))


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _is_zero(value):
    return _is_int(value) and value == 0


def _contradicts_pass(record):
    return record.get("withheld") is True \
        or record.get("blocked") is True \
        or record.get("passed") is False \
        or record.get("ok") is False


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
    market = str(row.get("market") or "").lower()
    if "double chance" in market:
        if not isinstance(cover, dict) \
                or cover.get("binding") != (
                    "board_generation_and_snapshot") \
                or cover.get("generation_id") != generation:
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
    return counts


def stamp_record(record, *, generation_id, artefacts, code_head,
                 counts=None):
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
    derived = _derived_counts(
        artefacts, generation, hashes, failures,
        expected_head=str(code_head))
    if derived is None or failures:
        raise ValueError(
            "board artefacts cannot be stamped: %s"
            % "; ".join(failures or ["derived counts unavailable"]))
    stamp = {
        "generation_id": generation,
        "board_fingerprint": board_fingerprint(generation, hashes),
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
    merged.update(derived)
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
    if not _is_zero(record.get("exit_code")) \
            or _failure_list(record) or not _status_passes(record) \
            or record.get("withheld") is not False \
            or _contradicts_pass(record):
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
                or record.get("unique_fixture_count") != unique:
            failures.append(
                "arbiter_verifier unique booked fixture count does "
                "not reconcile with the verdict bytes")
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
        malformed = False
        for slip_counts in composition.values():
            if not isinstance(slip_counts, dict) or any(
                    not _is_int(slip_counts.get(key))
                    for key in ("legs", "missing_verdict",
                                "leg_mismatch")):
                malformed = True
                continue
            total += slip_counts["legs"]
            missing += slip_counts["missing_verdict"]
            mismatch += slip_counts["leg_mismatch"]
        if malformed or total != derived_counts["leg_entries"] \
                or missing != 0 or mismatch != 0:
            failures.append(
                "self_check support composition does not reconcile "
                "with the slip leg entries in this generation")
    return failures


def _checklist_failures(record, self_check_verdict, warnings):
    final_gate = record.get("final_gate")
    items = record.get("items")
    failures = []
    if not _is_zero(record.get("validator_exit")) \
            or not _status_passes(record) \
            or _contradicts_pass(record) \
            or not isinstance(final_gate, dict) \
            or final_gate.get("blocked") is not False \
            or not isinstance(items, list) or not items:
        return ["checklist did not pass on this generation"]
    if self_check_verdict and record.get(
            "verifier_result") != self_check_verdict:
        failures.append(
            "checklist verifier result does not equal the self-check "
            "verdict word on this generation")
    nonblocking = final_gate.get("nonblocking_fails")
    if not isinstance(nonblocking, list) or any(
            not isinstance(value, str) for value in nonblocking):
        return failures + ["checklist did not pass on this generation"]
    actual_nonblocking = []
    for item in items:
        if not isinstance(item, dict) or not item.get("id") \
                or item.get("status") not in CHECKLIST_STATUSES:
            failures.append(
                "checklist item is malformed or carries an unknown "
                "status on this generation")
            continue
        if item.get("status") == "FAIL":
            if item.get("blocking") is True:
                failures.append(
                    "checklist blocking failure %s remains"
                    % item["id"])
            else:
                actual_nonblocking.append(str(item["id"]))
                if "funnel" in str(item["id"]).lower():
                    failures.append(
                        "checklist funnel failure %s can never ship"
                        % item["id"])
        if item.get("status") in ("WARN", "PENDING", "NA", "SKIPPED"):
            warnings.append(
                "checklist item %s status %s stays named and is not "
                "a clean checklist claim"
                % (item["id"], item["status"]))
        if item.get("status") == "PENDING" and item.get(
                "blocking") is True:
            failures.append(
                "checklist blocking pending item %s remains"
                % item["id"])
    if sorted(actual_nonblocking) != sorted(nonblocking):
        failures.append(
            "checklist non-blocking failure list does not exactly "
            "equal its non-blocking failed items")
    if actual_nonblocking and not record.get("ship_with_fail_reason") \
            and set(actual_nonblocking) != {"rep-fixtures"}:
        failures.append(
            "checklist non-blocking failures carry no recorded ship "
            "with fail reason and are not the one named house "
            "exception")
    return failures


def _release_failures(record):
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
        parsed = parsed.replace(tzinfo=datetime.timezone.utc)
    return parsed


def _coverage_failures(record, derived_counts, warnings):
    failures = []
    if not _status_passes(record) or _contradicts_pass(record) \
            or _failure_list(record):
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
            or isinstance(stale_after, bool) or stale_after < 0:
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
    header = str(record.get("header") or "")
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
                    != "PASS" or stage.get("passed") is False:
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
    if receipt.get("qc_sha256") != expected \
            or not str(receipt.get("qc_path") or "").strip() \
            or receipt.get("run_date") != run_date \
            or receipt.get("timezone") != "Africa/Lagos" \
            or _parse_time(receipt.get("written_wat")) is None:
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
            "generation_id": generation, "board_fingerprint": None,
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
        if record.get("board_fingerprint") != fingerprint:
            record_failures.append(
                "%s board fingerprint does not equal this generation "
                "fingerprint; the record judged different board bytes"
                % name)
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
                record, self_check_verdict, warnings))
        elif name == "release":
            record_failures.extend(_release_failures(record))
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
        "board_fingerprint": fingerprint,
        "artefact_sha256": hashes,
        "counts": derived_counts,
        "records": record_results,
    }
