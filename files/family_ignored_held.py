#!/usr/bin/env python3
"""Held census of ignored prior family rows failing open.

A prior contribution row that fails the shape judge in
decision_sources is ignored by name. By the owner decision of
27 December 2026 a corrupted row with a readable family counts
that family as already moved, so the family never moves the
same leg or candidate again. Its weight does not count as
spent, because the weight cannot be read. A row with no
readable family blocks nobody, so fresh movement beside such a
row still fails open and is named here.

This module is a held report only. It names the shape per record
and grants nothing.
"""
import json
import sys

import decision_sources as ds

FAMILY_ECHO_LIMIT = 64


def _grants():
    return {
        "behaviour_change": False,
        "merge": False,
        "board": False,
        "booking": False,
        "delivery": False,
        "halt_lift": False,
        "closes_issue": False,
    }


def _echo_family(family):
    if type(family) is not str or not family:
        return None
    if len(family) <= FAMILY_ECHO_LIMIT:
        return family
    return "%s...[%d chars]" % (
        family[:FAMILY_ECHO_LIMIT], len(family))


def _judge_prior(prior):
    """Valid rows and ignored rows with reasons, judged exactly
    as decision_sources judges a prior stamp.

    A duplicate valid family row stays valid and counts its
    weight as spent, exactly as the live judge counts it. The
    duplicate is named beside the row, never dropped into
    ignored, so spent and fails_open stay faithful.
    """
    valid = []
    ignored = []
    ignored_families = set()
    duplicates = []
    duplicate_index = {}
    seen_families = set()
    if type(prior) is not list:
        ignored.append({
            "family": None,
            "reason": "prior_contributions_not_a_list"})
        return valid, ignored, ignored_families, duplicates
    for row in prior:
        if type(row) is not dict:
            ignored.append({
                "family": None,
                "reason": "prior_contribution_not_a_record"})
            continue
        family = row.get("family")
        if type(family) is not str or not family:
            ignored.append({
                "family": None,
                "reason":
                    "prior_contribution_family_not_plain_string"})
            continue
        if not ds._finite_weight(row.get("weight")):
            ignored.append({
                "family": _echo_family(family),
                "reason":
                    "prior_contribution_weight_not_finite_number"})
            ignored_families.add(family)
            continue
        if family in seen_families:
            if family in duplicate_index:
                duplicates[duplicate_index[family]][
                    "duplicate_rows"] += 1
            else:
                duplicate_index[family] = len(duplicates)
                duplicates.append({
                    "family": _echo_family(family),
                    "duplicate_rows": 1})
        else:
            seen_families.add(family)
        valid.append(row)
    return valid, ignored, ignored_families, duplicates


def _fresh_kept(fresh_votes, valid_families):
    kept = []
    moved = set(valid_families)
    if type(fresh_votes) is not list:
        return kept
    for vote in fresh_votes:
        if type(vote) is not dict:
            continue
        family = vote.get("family")
        if type(family) is not str or not family:
            continue
        if not ds._finite_weight(vote.get("weight")):
            continue
        if family in moved:
            continue
        moved.add(family)
        kept.append(vote)
    return kept


def evaluate_family_ignored(records):
    """Name ignored prior rows and fresh movement per record.

    Each record carries prior_contributions, the stamp rows from
    an earlier call, and fresh_votes, the family votes offered
    now. The report recomputes valid spent weight, the fresh
    families kept under the once guard, and the fresh combined
    weight under the cap, beside the ignored rows by name.
    """
    rows = []
    malformed = 0
    fails_open_count = 0
    if type(records) is not list:
        records = []
    for index, record in enumerate(records):
        if type(record) is not dict:
            malformed += 1
            continue
        # An absent prior key is no stamp, not an ignored row.
        # A present null or junk stamp still judges as ignored.
        valid, ignored, ignored_families, duplicates = _judge_prior(
            record["prior_contributions"]
            if "prior_contributions" in record else [])
        valid_families = [row["family"] for row in valid]
        spent = sum(float(row["weight"]) for row in valid)
        spent = min(max(spent, 0.0), ds.TOTAL_WEIGHT_CAP)
        kept = _fresh_kept(record.get("fresh_votes"),
                           set(valid_families) | ignored_families)
        kept_families = [vote["family"] for vote in kept]
        wanted = 0.0
        wanted_saturated = False
        for vote in kept:
            weight = float(vote["weight"])
            # Judge overflow against the larger side. Float max
            # minus a small weight rounds back to float max, so
            # the plain comparison misses float max plus one,
            # and that sum itself rounds back to float max
            # instead of reading infinite. Subtracting the
            # larger side from float max is exact, so this
            # comparison names every true overflow.
            big = max(wanted, weight)
            small = min(wanted, weight)
            if small > sys.float_info.max - big:
                wanted = sys.float_info.max
                wanted_saturated = True
            else:
                wanted += weight
        remaining = ds.TOTAL_WEIGHT_CAP - spent
        combined = min(wanted, remaining) if remaining > 0 else 0.0
        moving_again = [_echo_family(name)
                        for name in kept_families
                        if name in ignored_families]
        # Count only beside actual fresh movement. A kept vote
        # at zero combined weight, cap already spent or weight
        # zero, moves nothing and reopens nothing.
        unidentifiable = any(
            item.get("family") is None for item in ignored)
        ignored_beside_fresh = bool(
            unidentifiable and combined > 0)
        fails_open = ignored_beside_fresh
        if fails_open:
            fails_open_count += 1
        row = {
            "index": index,
            "valid_prior_families": [
                _echo_family(name) for name in valid_families],
            "valid_spent_weight": round(spent, 6),
            "ignored": ignored,
            "ignored_families_moving_again": moving_again,
            "ignored_beside_fresh_movement": ignored_beside_fresh,
            "fresh_families_kept": [
                _echo_family(name) for name in kept_families],
            "fresh_wanted_weight": round(wanted, 6),
            "fresh_combined_weight": round(combined, 6),
            "cap": ds.TOTAL_WEIGHT_CAP,
            "cap_holds": combined <= ds.TOTAL_WEIGHT_CAP + 1e-9,
            "fails_open": fails_open,
        }
        if duplicates:
            row["duplicate_prior_families"] = duplicates
        if wanted_saturated:
            row["fresh_wanted_weight_saturated"] = True
        rows.append(row)
    return {
        "records": rows,
        "record_count": len(rows),
        "malformed_count": malformed,
        "fails_open_count": fails_open_count,
        "note": ("held report only, a corrupted prior row with "
                 "a readable family counts that family as moved "
                 "and no weight as spent, combined new weight "
                 "stays inside the cap"),
        "grants": _grants(),
    }


def main(argv):
    if len(argv) != 2:
        print("usage: family_ignored_held.py records.json",
              file=sys.stderr)
        return 2
    try:
        with open(argv[1], "r", encoding="utf-8") as handle:
            records = json.load(handle)
    except (OSError, ValueError) as error:
        print("cannot read records: %s" % error, file=sys.stderr)
        return 2
    print(json.dumps(evaluate_family_ignored(records),
                     indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
