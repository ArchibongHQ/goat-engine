#!/usr/bin/env python3
"""Release gate composition: one authoritative booking decision.

25 Dec 2026 incident: release_gate.json passed at 01:45 Nigerian
time while the Arbiter record withheld the board with booking not
allowed, the post-refresh validator had failed with do not book,
no checklist record existed, and the exact-head suite was red.
The release record alone read as permission because no code
composed the governing records before booking. A later timestamp
on one record never repairs a missing or failing record beside
it.

Booking authority is the composition, never one record. The
final validator, the Arbiter board verification, the checklist,
the exact-head suite record and the release gate must all be
present, all passing, and all stamped with the same board
generation identity. The checklist board fingerprint must match
the verdicts and slips bytes on disk, so a checklist that judged
other bytes is stale. Missing, corrupt, stale, mismatched or
failing records fail closed and are named superseded until a
fresh same-generation record replaces them.

Diagnostic assessment is explicit. It reports the same failures
for inspection and never grants booking, so a diagnostic release
pass can never be read as booking permission.
"""
import hashlib
import json
import os
import re
from datetime import datetime, timedelta, timezone

import board_generation
import booking_journal
import run_manifest

GENERATION_KEYS = ("generation_id", "board_generation_id",
                   "artefact_generation_id",
                   "artifact_generation_id")
# The pre-booking checklist has its own record name, so the
# post-booking final checklist in checklist.json can never
# overwrite the proof that judged the board before booking,
# and the early and main passes never overwrite each other.
REQUIRED_RECORDS = ("release_gate.json",
                    "checklist_prebooking.json",
                    "arbiter_record.json", "suite_result.json",
                    "manifest.json")
# The early pass has no release record producer. Its named
# governing set is the pre-booking checklist, the early Arbiter
# record and the exact-head suite record, all on the early
# generation with the early board fingerprint. That set is
# stricter than the suite record alone the early booker read
# before, and no main record can substitute for an early one.
EARLY_REQUIRED_RECORDS = ("early_checklist_prebooking.json",
                          "early_arbiter_record.json",
                          "suite_result.json")
SUITE_MAX_AGE = timedelta(hours=12)
_HEAD_RE = re.compile(r"^[0-9a-f]{40}$")


def _generation_id(doc):
    """(identity, conflict) from one record's generation stamps."""
    values = {str(doc[key]).strip() for key in GENERATION_KEYS
              if isinstance(doc.get(key), str) and doc[key].strip()}
    if len(values) > 1:
        return None, sorted(values)
    return (values.pop() if values else None), None


def _load(run_dir, name, failures):
    path = os.path.join(run_dir, name)
    try:
        with open(path, encoding="utf-8") as fh:
            doc = booking_journal.strict_json_load(fh)
    except FileNotFoundError:
        failures.append(
            "%s is missing; the composition is incomplete and "
            "any earlier pass beside it is superseded until a "
            "fresh same-generation %s is recorded" % (name, name))
        return None
    except (OSError, ValueError) as exc:
        failures.append(
            "%s is unreadable (%s); it is superseded until a "
            "fresh same-generation record replaces it"
            % (name, exc))
        return None
    if not isinstance(doc, dict):
        failures.append(
            "%s is not a JSON object; it is superseded until a "
            "fresh same-generation record replaces it" % name)
        return None
    return doc


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


# Checklist items that can only pass after codes exist and the
# board is delivered. A pre-booking checklist may leave exactly
# these blocking items pending; every other blocking item must
# have passed before booking. The post-booking final checklist
# still judges them after booking.
PREBOOKING_PENDING = frozenset({
    "book-live", "book-buffer", "book-verify",
    "postbook-quality", "rep-deliver", "wa-deliver",
})


def _checklist_template(failures):
    """Template item identifiers and blocking flags, or None.

    The checklist record must never grade itself. Composition
    reads the template beside this module and requires exactly
    those items with exactly those blocking flags, so a record
    cannot demote a blocking failure to a warning by flipping
    its own flag, omit an item it never judged, duplicate an
    easy pass, or invent an item. A missing or corrupt
    template fails closed.
    """
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "run_checklist.json")
    try:
        with open(path, encoding="utf-8") as fh:
            template = booking_journal.strict_json_load(fh)
        items = template["items"]
        result = {}
        for item in items:
            item_id = item["id"]
            if not isinstance(item_id, str) or not item_id \
                    or item_id in result \
                    or not isinstance(item.get("blocking"), bool):
                raise ValueError("malformed template item %r"
                                 % (item,))
            result[item_id] = item["blocking"]
        if not result or not PREBOOKING_PENDING.issubset(result):
            raise ValueError(
                "template does not carry every named "
                "pre-booking pending item")
        return result
    except (OSError, ValueError, KeyError, TypeError) as exc:
        failures.append(
            "checklist template run_checklist.json beside the "
            "composition module is missing or corrupt (%s); "
            "the checklist record cannot be judged against "
            "the template and booking stops until the template "
            "is restored" % exc)
        return None


def _check_release(doc, failures):
    if doc.get("passed") is not True or doc.get("withheld") is not False:
        failures.append(
            "release gate record did not pass cleanly "
            "(passed=%r, withheld=%r); it is superseded until "
            "the release gate passes on the current generation"
            % (doc.get("passed"), doc.get("withheld")))
    checks = doc.get("checks")
    if not isinstance(checks, dict) or not checks:
        failures.append(
            "release gate record carries no individual checks; "
            "a bare passed flag is a hollow record and is "
            "superseded until the release gate records every "
            "check it judged")
        return
    for name, check in sorted(checks.items()):
        passed = check.get("passed") if isinstance(check, dict) \
            else check
        if passed is not True:
            failures.append(
                "release gate check %s did not pass; a passing "
                "summary beside a failed check never authorises "
                "booking" % name)


def _check_checklist(run_dir, doc, failures, early=False):
    # The record must be the named pre-booking pass. An
    # interim, post-booking or closeout checklist can never
    # satisfy the booking composition, even when its items
    # happen to fit the pending rule.
    final_gate = doc.get("final_gate") \
        if isinstance(doc.get("final_gate"), dict) else {}
    if doc.get("checklist_pass") != "pre-booking" \
            or final_gate.get("pass") != "pre-booking" \
            or final_gate.get("final") is not True:
        failures.append(
            "checklist record is not the named pre-booking "
            "pass (checklist_pass=%r, final_gate pass=%r); "
            "only the pre-booking pass that judged the board "
            "before booking can govern booking, and this "
            "record is superseded until that pass runs"
            % (doc.get("checklist_pass"),
               final_gate.get("pass")))
    template = _checklist_template(failures)
    if doc.get("validator_exit") != 0 or isinstance(
            doc.get("validator_exit"), bool):
        failures.append(
            "final validator did not pass (validator_exit=%r in "
            "the pre-booking checklist record); a release pass never overrides a "
            "failed validator, and the checklist record is "
            "superseded until the validator passes on the "
            "current generation" % (doc.get("validator_exit"),))
    if doc.get("verifier_exit") != 0 or isinstance(
            doc.get("verifier_exit"), bool):
        failures.append(
            "verifier did not pass (verifier_exit=%r in "
            "the pre-booking checklist record); a missing verifier exit is a "
            "wiring failure, never a pass"
            % (doc.get("verifier_exit"),))
    verifier_result = doc.get("verifier_result")
    if str(verifier_result or "").strip().upper() not in (
            "PASS", "PASS_LABELLED"):
        failures.append(
            "verifier result %r in the pre-booking checklist record is not the "
            "exact labelled pass verdict" % (verifier_result,))
    final_gate = doc.get("final_gate")
    if not isinstance(final_gate, dict):
        failures.append(
            "the pre-booking checklist record carries no final_gate record; the "
            "checklist verdict is unproven and superseded until "
            "a final checklist run records it")
        final_gate = {}
    elif final_gate.get("blocked") is not False:
        failures.append(
            "final checklist gate is blocked; the board is "
            "withheld until the blocking checklist failures are "
            "fixed at cause and the checklist reruns")
    nonblocking = final_gate.get("nonblocking_fails") or []
    ship_reason = str(
        final_gate.get("ship_with_fail_reason") or "").strip()
    items = doc.get("items")
    if not isinstance(items, list) or not items:
        failures.append(
            "the pre-booking checklist record carries no checklist items; an empty "
            "checklist is a hollow record and is superseded "
            "until a real checklist run records every item")
        items = []
    counts = {}
    for item in items:
        if isinstance(item, dict):
            status = item.get("status")
            counts[status] = counts.get(status, 0) + 1
    summary = doc.get("summary")
    if not isinstance(summary, dict) or not summary:
        failures.append(
            "the pre-booking checklist record carries no summary counts; the "
            "checklist verdict cannot be reconciled with its "
            "items and is superseded")
    else:
        for status in ("PASS", "FAIL", "WARN", "N/A", "PENDING"):
            recorded = summary.get(status, 0)
            if recorded != counts.get(status, 0):
                failures.append(
                    "checklist summary count for %s is %r but "
                    "the items hold %d; summary and items "
                    "disagree, so the record is superseded"
                    % (status, recorded, counts.get(status, 0)))
    if template is not None:
        item_ids = [item.get("id") if isinstance(item, dict)
                    else None for item in items]
        duplicates = sorted({
            item_id for item_id in item_ids
            if item_id is not None
            and item_ids.count(item_id) > 1})
        missing = sorted(set(template) - set(item_ids))
        unknown = sorted({
            str(item_id) for item_id in item_ids
            if item_id not in template})
        if missing or duplicates or unknown:
            failures.append(
                "pre-booking checklist items do not match the "
                "checklist template exactly (missing %s, "
                "duplicate %s, unknown %s); a checklist that "
                "omits, repeats or invents an item never "
                "judged the full board and is superseded "
                "until the full pre-booking pass runs"
                % (missing, duplicates, unknown))
        statuses = {}
        for item in items:
            if isinstance(item, dict) \
                    and item.get("id") not in statuses:
                statuses[item.get("id")] = item.get("status")
        wrong_pending = [
            item_id for item_id in sorted(PREBOOKING_PENDING)
            if statuses.get(item_id) != "PENDING"]
        if wrong_pending:
            failures.append(
                "named booking, post-booking and delivery "
                "checklist items %s must be exactly pending "
                "in the pre-booking checklist; stale booking, "
                "codes or delivery evidence from an earlier "
                "board can never pass them before this board "
                "books" % (wrong_pending,))
        pending_ids = {
            item.get("id") for item in items
            if isinstance(item, dict)
            and item.get("status") == "PENDING"}
        extra_pending = sorted(
            str(item_id) for item_id in
            pending_ids - set(PREBOOKING_PENDING))
        if extra_pending:
            failures.append(
                "pre-booking checklist items %s are pending "
                "outside the six named booking, post-booking "
                "and delivery items; exactly those six items "
                "may wait until after codes exist, whatever "
                "blocking flag an extra pending item carries, "
                "so this checklist is superseded until the "
                "full pre-booking pass judges every other item"
                % (extra_pending,))
    for item in items:
        if not isinstance(item, dict):
            failures.append(
                "checklist item %r is not a record; the "
                "checklist is superseded until every item is "
                "a named verdict" % (item,))
            continue
        item_id = item.get("id")
        status = item.get("status")
        if status not in ("PASS", "FAIL", "WARN", "N/A",
                          "PENDING"):
            failures.append(
                "checklist item %s carries unknown status %r; "
                "an unknown verdict never ships"
                % (item_id, status))
            continue
        template_blocking = (
            template.get(item_id) if template is not None
            else item.get("blocking"))
        if template is not None and item_id in template \
                and item.get("blocking") is not template_blocking:
            failures.append(
                "checklist item %s blocking flag %r does not "
                "match the template blocking flag %r; the "
                "record must never demote or promote its own "
                "items, and it is superseded until the "
                "checklist reruns from the template"
                % (item_id, item.get("blocking"),
                   template_blocking))
            continue
        if template_blocking is True and status == "PENDING" \
                and item_id not in PREBOOKING_PENDING:
            failures.append(
                "blocking checklist item %s is still pending "
                "before booking; only the named booking, "
                "post-booking and delivery items may wait "
                "until after codes exist" % item_id)
            continue
        if template_blocking is True and status in (
                "WARN", "N/A"):
            failures.append(
                "blocking checklist item %s reads %s before "
                "booking; a blocking item must pass, not warn "
                "or read not applicable" % (item_id, status))
            continue
        if status != "FAIL":
            continue
        if template_blocking is True:
            failures.append(
                "blocking checklist failure %s remains; booking "
                "stops until it is fixed at cause" % item_id)
        elif item_id not in nonblocking:
            failures.append(
                "checklist failure %s is not named in the final "
                "gate nonblocking list; an unnamed failure never "
                "ships" % item_id)
        elif item_id != "rep-fixtures" and not ship_reason:
            failures.append(
                "checklist failure %s ships only with a recorded "
                "ship-with-fail reason; none is recorded"
                % item_id)
    fingerprint = doc.get("board_fingerprint")
    if not isinstance(fingerprint, dict) or not fingerprint:
        failures.append(
            "the pre-booking checklist record carries no board fingerprint; which "
            "verdicts and slips bytes it judged is unproven and "
            "the record is superseded until a checklist run "
            "fingerprints the current generation")
        return
    board_names = board_generation.BOARD_FILES[bool(early)]
    for key, name in (("verdicts", board_names[0]),
                      ("slips", board_names[1])):
        entry = fingerprint.get(key)
        recorded = entry.get("sha256") if isinstance(entry, dict) \
            else None
        path = os.path.join(run_dir, name)
        if not recorded:
            failures.append(
                "checklist board fingerprint names no %s hash; "
                "the checklist generation is unproven" % key)
            continue
        try:
            current = _sha256_file(path)
        except OSError:
            failures.append(
                "%s is missing beside the checklist fingerprint; "
                "the checklist judged bytes that no longer exist "
                "and is superseded" % name)
            continue
        if current != recorded:
            failures.append(
                "checklist board fingerprint for %s does not "
                "match the %s bytes on disk; the checklist judged "
                "an earlier generation and is superseded until "
                "it reruns on the current verdicts and slips"
                % (key, name))


def _check_arbiter(doc, failures):
    try:
        import arbiter_judge
        judge_decision = arbiter_judge.judge_gate_decision(doc)
    except Exception:
        judge_decision = {"ok": False,
                          "reasons": ["judge_census_malformed"]}
    if not judge_decision.get("ok"):
        failures.append(
            "Arbiter judge gate failed: %s; a booking boundary "
            "re-check refuses a record whose judge census does "
            "not prove three distinct decided fixtures with "
            "present classes covered"
            % ", ".join(judge_decision.get("reasons") or
                        ["judge_gate_failed"]))
    try:
        import arbiter_census_recount
        census_reasons = list(
            arbiter_census_recount.fresh_census_result_reasons(doc))
    except Exception:
        census_reasons = ["arbiter_fresh_census_invalid_type"]
    if census_reasons:
        failures.append(
            "Arbiter fresh census failed: %s; absent, null, "
            "wrong-type or unrecounted fresh census withholds "
            "promotion and refuses booking"
            % ", ".join(census_reasons))
    verification = doc.get("board_verification")
    if doc.get("withheld") is not False or \
            doc.get("booking_allowed") is not True:
        failures.append(
            "Arbiter record withholds the board or does not "
            "allow booking (withheld=%r, booking_allowed=%r); "
            "a release pass never overrides the Arbiter record, "
            "which is superseded only by a fresh Arbiter "
            "verification that allows booking on the current "
            "generation"
            % (doc.get("withheld"), doc.get("booking_allowed")))
    if not isinstance(verification, dict):
        failures.append(
            "Arbiter record carries no board_verification; the "
            "Arbiter board verification is unproven and the "
            "record is superseded until the verifier runs on "
            "the current generation")
        return
    if verification.get("ok") is not True or \
            verification.get("withheld") is not False or \
            verification.get("booking_allowed") is not True or \
            verification.get("failures"):
        failures.append(
            "Arbiter board verification did not pass cleanly "
            "(ok=%r, withheld=%r, booking_allowed=%r, "
            "failures=%r); booking stops until the named "
            "failures are fixed at cause and the board verifies "
            "again"
            % (verification.get("ok"),
               verification.get("withheld"),
               verification.get("booking_allowed"),
               verification.get("failures")))


def _check_suite(run_dir, doc, failures, expected_head, now):
    if doc.get("status") != "PASS" or doc.get("exit_code") != 0 \
            or isinstance(doc.get("exit_code"), bool):
        failures.append(
            "exact-head suite record is not a clean pass "
            "(status=%r, exit_code=%r, result=%r); a red suite "
            "stops booking and the record is superseded only by "
            "a fresh green suite run recorded on the exact head"
            % (doc.get("status"), doc.get("exit_code"),
               doc.get("result_line")))
    result_line = str(doc.get("result_line") or "").strip()
    if not re.fullmatch(
            r"OK( \(skipped=\d+(, expected failures=\d+)?\))?",
            result_line):
        failures.append(
            "suite record result line %r is not an OK result; "
            "an exit code alone never proves a green suite"
            % result_line)
    head = str(doc.get("repo_head") or "")
    if not _HEAD_RE.match(head):
        failures.append(
            "suite record is not bound to an exact code head "
            "(repo_head=%r); a suite pass on an unnamed head "
            "never opens booking" % (doc.get("repo_head"),))
    elif expected_head and head != expected_head:
        failures.append(
            "suite record head %s does not equal the executing "
            "head %s; the green suite proved another head and "
            "is superseded until the suite runs and records on "
            "this head" % (head[:12], str(expected_head)[:12]))
    run_date = os.path.basename(os.path.abspath(run_dir))
    if len(run_date) == 10 and doc.get("run_date") != run_date:
        failures.append(
            "suite record is for run date %r, not %s; a leftover "
            "record from another run is superseded and never "
            "opens booking" % (doc.get("run_date"), run_date))
    try:
        recorded = datetime.fromisoformat(
            str(doc.get("recorded_at_utc")).replace("Z", "+00:00"))
        if recorded.tzinfo is None:
            recorded = recorded.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        failures.append(
            "suite record has no readable recorded_at_utc; its "
            "freshness is unproven and it is superseded until a "
            "fresh green run is recorded")
        recorded = None
    if recorded is not None:
        if recorded > now + timedelta(minutes=5):
            failures.append(
                "suite record is dated in the future (%s); booking "
                "stops until a real green run is recorded"
                % doc.get("recorded_at_utc"))
        elif now - recorded > SUITE_MAX_AGE:
            failures.append(
                "suite record is stale, recorded %s, over twelve "
                "hours ago; it is superseded until the suite runs "
                "green again for this board"
                % doc.get("recorded_at_utc"))
    try:
        completed = datetime.fromisoformat(
            str(doc.get("log_completed_at_utc")).replace(
                "Z", "+00:00"))
        if completed.tzinfo is None:
            completed = completed.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        failures.append(
            "suite log completion time is missing or "
            "unreadable in the suite record; a fresh recorded "
            "time beside an old log can never prove a fresh "
            "run, and the record is superseded until a fresh "
            "green suite log is recorded")
        return
    if completed > now + timedelta(minutes=5):
        failures.append(
            "suite log completion time is in the future (%s); "
            "booking stops until a real green run is recorded"
            % doc.get("log_completed_at_utc"))
    elif now - completed > SUITE_MAX_AGE:
        failures.append(
            "suite log completion time is stale, completed "
            "%s, over twelve hours ago; recording an old log "
            "again can never make it fresh, and the record is "
            "superseded until the suite runs green again for "
            "this board" % doc.get("log_completed_at_utc"))



def _check_manifest(run_dir, doc, failures):
    """Stale manifest refuses booking by name (lane 269).

    The manifest is the board record Free Trial and readers
    trust for slip totals. A slips rebuild beside a stale
    manifest shipped 3 odds empty on paper while four legs sat
    in slips.json. Composition is the booking gate every
    booker calls, so the stale check lives here, not only in
    a command line mode nobody runs before booking.
    """
    try:
        problems = run_manifest.check_manifest_against_run(
            doc, run_dir)
    except Exception as exc:  # fail closed, named, never crash
        problems = ["manifest malformed: stale check failed (%s); "
                    "booking refused until manifest, gate and "
                    "checklist rerun on the current slips"
                    % type(exc).__name__]
    for problem in problems:
        failures.append(
            "manifest.json stale beside slips.json: %s; the "
            "manifest is superseded until manifest, gate and "
            "checklist rerun on the current slips" % problem)


def assess_release_composition(run_dir, expected_head=None,
                               now=None, diagnostic=False,
                               early=False):
    """One authoritative gate decision for a run folder.

    Returns passed, withheld, booking_allowed, mode,
    generation_id, failures, superseded record names and a
    per-record summary. Booking is allowed only when every
    required record is present, passing and stamped with the
    same generation identity, in authoritative mode.
    """
    now = now or datetime.now(timezone.utc)
    failures = []
    # Failures are bucketed by the record they judge, so the
    # superseded list names exactly the stale records. A failure
    # sentence that merely mentions another record, for example
    # that a release pass never overrides a failed validator,
    # must never mark the mentioned record superseded.
    required = EARLY_REQUIRED_RECORDS if early \
        else REQUIRED_RECORDS
    buckets = {name: [] for name in required}
    docs = {}
    for name in required:
        docs[name] = _load(run_dir, name, buckets[name])
    if docs.get("release_gate.json") is not None:
        _check_release(docs["release_gate.json"],
                       buckets["release_gate.json"])
    checklist_name = ("early_checklist_prebooking.json" if early
                      else "checklist_prebooking.json")
    if docs[checklist_name] is not None:
        _check_checklist(run_dir, docs[checklist_name],
                         buckets[checklist_name], early=early)
    arbiter_name = "early_arbiter_record.json" if early \
        else "arbiter_record.json"
    if docs[arbiter_name] is not None:
        _check_arbiter(docs[arbiter_name],
                       buckets[arbiter_name])
    if not diagnostic and not expected_head:
        # Lane702 c4: the sentinel stays None in the signature
        # and no required Python signature is claimed, but an
        # authoritative decision with omitted, None or empty
        # expected head refuses by name. The suite record head
        # alone never proves which code is executing; only the
        # executing head helper bound to the release record
        # may name it. Diagnostic mode is unchanged.
        buckets["suite_result.json"].append(
            "missing executing head: authoritative composition "
            "was given no executing head (expected_head "
            "omitted, None or empty); the suite record head "
            "alone never proves which code is executing, so "
            "booking refuses until the executing head helper "
            "binds the release record to the executing files")
    if docs["suite_result.json"] is not None:
        _check_suite(run_dir, docs["suite_result.json"],
                     buckets["suite_result.json"],
                     expected_head, now)
    if not early and docs.get("manifest.json") is not None:
        _check_manifest(run_dir, docs["manifest.json"],
                        buckets["manifest.json"])
    # One board content fingerprint across every governing
    # record. A copied record that judged other selections
    # refuses even when its generation string matches, and a
    # record with no fingerprint cannot prove which board it
    # judged.
    current_fingerprint = \
        board_generation.board_content_fingerprint_files(
            run_dir, early=early)
    for name in required:
        doc = docs[name]
        if doc is None or name == "manifest.json":
            continue
        stamped = doc.get("board_content_fingerprint")
        stamped_sha = stamped.get("sha256") \
            if isinstance(stamped, dict) else None
        if not stamped_sha:
            buckets[name].append(
                "%s carries no board content fingerprint; "
                "which selections it judged is unproven and "
                "the record is superseded until a producer "
                "stamps the current board fingerprint" % name)
        elif current_fingerprint is None:
            buckets[name].append(
                "%s board content fingerprint cannot be "
                "verified because the board files are missing "
                "or unreadable; the record is superseded "
                "until the current board exists" % name)
        elif stamped_sha != current_fingerprint["sha256"]:
            buckets[name].append(
                "%s board content fingerprint does not match "
                "the current board selections; it judged an "
                "earlier board and is superseded until it "
                "reruns on the current generation" % name)
    for name in required:
        failures.extend(buckets[name])
    # One generation identity across every governing record.
    # A record with no stamp cannot prove it judged this board,
    # and two different stamps prove two different boards; both
    # fail closed and name the stale side superseded.
    identities = {}
    for name in required:
        doc = docs[name]
        if doc is None:
            continue
        identity, conflict = _generation_id(doc)
        if name == "manifest.json" and not identity:
            binding = doc.get("artefact_binding") or {}
            identity = binding.get("generation_id")
        identities[name] = identity
        if conflict:
            buckets[name].append(
                "%s carries conflicting generation identities %s; "
                "the record is superseded until one generation "
                "stamps it" % (name, conflict))
            failures.append(buckets[name][-1])
        elif not identity:
            buckets[name].append(
                "%s carries no generation identity stamp; that "
                "it judged the current board generation is "
                "unproven and the record is superseded until a "
                "same-generation record replaces it" % name)
            failures.append(buckets[name][-1])
    present = {value for value in identities.values() if value}
    generation_id = next(iter(present)) if len(present) == 1 \
        else None
    if len(present) > 1:
        failures.append(
            "governing records carry different generation "
            "identities %s; they judged different board "
            "generations, the older records are superseded, and "
            "booking stops until every record is restamped on "
            "one generation" % (identities,))
    elif generation_id:
        for name in board_generation.BOARD_FILES[bool(early)]:
            path = os.path.join(run_dir, name)
            try:
                with open(path, encoding="utf-8") as fh:
                    doc = booking_journal.strict_json_load(fh)
            except (OSError, ValueError) as exc:
                if "duplicate JSON key" in str(exc):
                    failures.append(
                        "%s is unreadable (%s); duplicate keys "
                        "can hide an earlier generation stamp, "
                        "so the record is superseded until a "
                        "fresh same-generation record replaces it"
                        % (name, exc))
                continue  # fingerprint check already named it
            if isinstance(doc, dict):
                identity, conflict = _generation_id(doc)
                if conflict or identity != generation_id:
                    failures.append(
                        "%s generation identity %r does not match "
                        "the governing generation %r; the board "
                        "artefacts and gate records are from "
                        "different generations and the stale side "
                        "is superseded"
                        % (name, identity or conflict,
                           generation_id))
    composition_passed = not failures
    superseded = sorted(
        name for name in required
        if docs[name] is None or buckets[name]
        or (len(present) > 1 and identities.get(name)))
    if diagnostic:
        failures = failures + [
            "diagnostic assessment only; a diagnostic release "
            "pass never grants booking permission"]
    booking_allowed = composition_passed and not diagnostic
    return {
        "passed": booking_allowed,
        "composition_passed": composition_passed,
        "withheld": not booking_allowed,
        "booking_allowed": booking_allowed,
        "mode": ("diagnostic" if diagnostic else
                 "authoritative-early" if early
                 else "authoritative"),
        "generation_id": generation_id,
        "expected_head": expected_head or None,
        "suite_head": (docs["suite_result.json"].get("repo_head")
                       if isinstance(docs.get("suite_result.json"),
                                     dict) else None),
        "failures": failures,
        "superseded": superseded if not composition_passed else [],
        "records": {
            name: {"present": docs[name] is not None,
                   "generation_id": identities.get(name)}
            for name in required},
    }
