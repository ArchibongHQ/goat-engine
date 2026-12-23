#!/usr/bin/env python3
"""Completeness and coverage check for one board run folder.

22 Dec 2026 this check lived only as inline code in a scratch run
script, so no test could prove the coverage collapse simulation
and no other runner shared it. It now lives in the repository:
every acquired fixture needs a verdict row or a named exclusion,
every slip leg must come from the verdicts, and a board whose
slip legs cover six or fewer unique fixtures while more than
twenty fixtures were acquired is withheld, never padded.
23 Dec 2026: eighty eligible selections, twenty two unique
booked fixtures and most categories empty passed with warnings,
so the gate now also withholds when eligible selections reach
ten and either unique slip or booked fixtures fall below one
quarter of eligible, or over half the feasible core categories ship empty under the
shared empty-majority gate approved 23 Dec 2026.
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import board_presentation
import empty_majority_gate


def _parse_time(value):
    if not value:
        return None
    text = str(value).strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _load(run_dir, name):
    with open(os.path.join(run_dir, name), encoding="utf-8") as fh:
        return json.load(fh)


def check_completeness(run_dir):
    """Return the completeness record for one run folder."""
    fixtures = _load(run_dir, "fixtures.json")
    verdicts_doc = _load(run_dir, "verdicts.json")
    verdicts = verdicts_doc.get("verdicts", []) \
        if isinstance(verdicts_doc, dict) else verdicts_doc
    slips_doc = _load(run_dir, "slips.json")
    slips = slips_doc.get("slips", []) \
        if isinstance(slips_doc, dict) else slips_doc
    phantom = []
    if os.path.exists(os.path.join(
            run_dir, "phantom_exclusions.json")):
        phantom = _load(run_dir, "phantom_exclusions.json").get(
            "excluded_phantom_fixtures", [])
    # A placeholder fixture with priced bindable markets is a
    # real fixture and must not be phantom excluded. The
    # checklist judges the same evidence through
    # board_presentation, so this check uses that probe too.
    # On 22 Dec 2026 this check excluded two such fixtures
    # while the checklist failed them as dropped, and the
    # board withheld at the final checklist instead of at
    # the completeness seam where the drop happened.
    try:
        import board_presentation as _bp
    except Exception:
        _bp = None
    listed_by_id = {str(f.get("eventId")): f for f in fixtures
                    if isinstance(f, dict) and f.get("eventId")}
    excluded_ids = set()
    for row in phantom:
        if not row.get("eventId"):
            continue
        event_id = str(row.get("eventId"))
        listed = listed_by_id.get(event_id) or {}
        if _bp is not None and _bp.placeholder_markets_bind(listed):
            continue
        excluded_ids.add(event_id)
    fixture_ids = [str(f.get("eventId")) for f in fixtures
                   if f.get("eventId")
                   and str(f.get("eventId")) not in excluded_ids]
    verdict_by_id = {}
    problems = []
    for row in verdicts:
        event_id = str(row.get("eventId")
                       or row.get("event_id") or "")
        if event_id:
            verdict_by_id[event_id] = row
        selection = row.get("selection") or row.get("pick") \
            or row.get("market")
        reason = row.get("reason") or row.get("no_bet_reason") \
            or row.get("exclusion_reason") or row.get("rationale")
        if not selection and not reason:
            problems.append(
                "one verdict row has neither a selection nor a "
                "reason, so its exclusion is unexplained")
    missing = [event_id for event_id in fixture_ids
               if event_id not in verdict_by_id]
    if missing:
        problems.append(
            "the count of fixtures with no verdict row and no "
            "exclusion reason is %d, which is the count of "
            "acquired fixtures the board would silently drop"
            % len(missing))
    leg_ids = []
    thin_truth = []
    for slip in slips:
        legs = slip.get("legs") or slip.get("selections") or []
        name = slip.get("name") or slip.get("category") \
            or "one unnamed slip"
        for leg in legs:
            if isinstance(leg, dict) and (
                    leg.get("eventId") or leg.get("event_id")):
                leg_ids.append(str(leg.get("eventId")
                                   or leg.get("event_id")))
        if len(legs) == 0 and not (
                (slip.get("category") or slip.get("name"))
                == "singles_basket" and any(
                    (single or {}).get("legs")
                    for single in slip.get("singles") or [])):
            thin_truth.append(
                "The slip named %s has zero legs, where zero "
                "means no leg qualified, so it ships empty and "
                "honestly named and is never padded." % name)
    unique_leg_fixtures = sorted(set(leg_ids))
    outside = [event_id for event_id in unique_leg_fixtures
               if event_id not in verdict_by_id]
    if outside:
        problems.append(
            "the count of slip leg fixtures outside the Arbiter "
            "verdicts is %d, which means the final Arbiter pick "
            "did not feed the slip builder for those legs"
            % len(outside))
    if len(fixture_ids) > 20 and leg_ids \
            and len(unique_leg_fixtures) <= 6:
        problems.append(
            "the count of unique fixtures across all slip legs "
            "is %d, which is six or fewer while the acquired "
            "fixture count is %d, so the board repeats the six "
            "fixture fault and is withheld"
            % (len(unique_leg_fixtures), len(fixture_ids)))
    # One denominator across release gate, checklist and this
    # record: selections still bookable outside the thirty minute
    # kickoff buffer at booking time. Counting every eligible
    # selection set a floor of nineteen on the fresh board of
    # 23 Dec 2026 when only forty seven selections were still
    # bookable and the clean pool held fifteen fixtures, so
    # the record failed a board no allocation could pass and
    # nobody wired it into delivery. Bookable eligible sets
    # floor twelve there: fifteen slip fixtures pass, nine
    # booked fixtures fail, which is the real collapse.
    reference = None
    codes_path = os.path.join(run_dir, "codes.json")
    if os.path.exists(codes_path):
        try:
            reference = _parse_time(
                _load(run_dir, "codes.json").get(
                    "generated_at_utc"))
        except Exception:
            reference = None
    if reference is None and isinstance(slips_doc, dict):
        reference = _parse_time(slips_doc.get("generated_at"))

    def _bookable(row):
        if reference is None:
            return True
        kickoff = _parse_time(row.get("kickoff_wat")
                              or row.get("kickoff_utc"))
        if kickoff is None:
            return True
        return kickoff > reference + timedelta(
            minutes=board_presentation.BOOKABLE_BUFFER_MINUTES)

    eligible = [row for row in verdicts
                if str(row.get("verdict") or "").upper()
                == "SELECTION"
                and row.get("slip_eligible") is True
                and _bookable(row)]
    try:
        with open(os.path.join(
                os.path.dirname(os.path.abspath(__file__)),
                "slips_config.json"), encoding="utf-8") as fh:
            gate_config = json.load(fh)
    except (OSError, ValueError):
        gate_config = None
    gate_result = empty_majority_gate.assess(
        slips_doc, stage="completeness",
        eligible_count=len(eligible), config=gate_config)
    empty_count = gate_result["empty_active_category_count"]
    booked_ids = []
    codes_path = os.path.join(run_dir, "codes.json")
    if os.path.exists(codes_path):
        try:
            codes = _load(run_dir, "codes.json")
            manifest = codes.get("booking_manifest") or {}
            for slip in manifest.get("slips") or []:
                if not slip.get("code"):
                    continue
                for leg in slip.get("legs") or []:
                    if isinstance(leg, dict) and (
                            leg.get("eventId")
                            or leg.get("event_id")):
                        booked_ids.append(str(
                            leg.get("eventId")
                            or leg.get("event_id")))
        except Exception as exc:
            problems.append(
                "the booked codes record could not be read, "
                "so booked coverage cannot be proven: %r" % exc)
    if len(eligible) >= 10:
        floor = -(-len(eligible) // 4)
        if len(unique_leg_fixtures) < floor:
            problems.append(
                "the count of unique fixtures across all slip "
                "legs is %d, which is below one quarter of the "
                "%d slip eligible selections, floor %d, so "
                "selections are not reaching slips and the "
                "board is withheld"
                % (len(unique_leg_fixtures), len(eligible), floor))
        if booked_ids and len(set(booked_ids)) < floor:
            problems.append(
                "the count of unique booked fixtures is %d, "
                "which is below one quarter of the %d slip "
                "eligible selections, floor %d, so booking "
                "drops collapsed coverage after the pre "
                "booking gate and the board is withheld"
                % (len(set(booked_ids)), len(eligible), floor))
        problems.extend(gate_result["failures"])
    if len(eligible) < 10 and isinstance(slips_doc, dict) \
            and slips_doc.get("empty_majority_gate"):
        problems.extend(gate_result["failures"])
    return {
        "acquired_fixture_count": len(fixture_ids),
        "verdict_row_count": len(verdicts),
        "missing_fixture_count": len(missing),
        "missing_event_ids": missing,
        "slip_category_count": gate_result[
            "active_category_count"],
        "feasible_core_category_count": len(
            gate_result["feasible_core"]),
        "empty_core_category_count": len(
            gate_result["empty_core"]),
        "empty_optional_category_count": len(
            gate_result["optional_empty"]),
        "historical_retired_rows": gate_result[
            "historical_retired_rows"],
        "empty_majority_gate": {
            "passed": gate_result["passed"],
            "failures": gate_result["failures"],
            "evidence": gate_result["evidence"],
            "board_type": gate_result["board_type"],
            "config_version": gate_result["config_version"],
        },
        "slip_leg_count": len(leg_ids),
        "unique_slip_fixture_count": len(unique_leg_fixtures),
        "eligible_selection_count": len(eligible),
        "empty_slip_category_count": empty_count,
        "unique_booked_fixture_count": len(set(booked_ids)),
        "thin_truth": thin_truth,
        "problems": problems,
    }


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 1:
        print("usage: completeness_coverage.py <run_dir>",
              file=sys.stderr)
        return 2
    record = check_completeness(argv[0])
    path = os.path.join(argv[0],
                        "completeness_coverage_record.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(record, fh, indent=1)
        fh.write("\n")
    for line in record["thin_truth"]:
        print(line)
    print("The completeness and coverage record was written. "
          "The acquired fixture count is %d, which counts "
          "fixtures after named phantom exclusions. The verdict "
          "row count is %d, which counts one row per judged "
          "fixture. The unique slip fixture count is %d, which "
          "counts distinct fixtures across all slip legs."
          % (record["acquired_fixture_count"],
             record["verdict_row_count"],
             record["unique_slip_fixture_count"]))
    if record["problems"]:
        print("The completeness and coverage check failed "
              "because " + "; ".join(record["problems"]) + ".",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
