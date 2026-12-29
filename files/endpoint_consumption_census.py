#!/usr/bin/env python3
"""Producer, reader, consumption census for restored families.

Lane 4330, 28 December 2026. On the 28 December board all thirteen
restored endpoint families read present 0 of 82 and consumed false,
and nothing alarmed. The attach stage also ran before the MSport
and consensus producers wrote their files, so producer inputs that
existed later in the run never reached the reader. Arrival is not
use, and attachment is not consumption.

This census keeps the stages separate per family:

- present: lawful records attached to eligible fixtures, from the
  restored coverage summary.
- consumed: a reader actually read the family. For decision
  families that means a decision source contribution row on a
  verdict. For context families it means an explicit reader
  marker on the verdict; present on an event is arrival only.
- affected: a consumed contribution was non-zero, so the family
  moved a number. Context families never affect selections.

A family consumed on zero fixtures alarms by name unless the
caller records a lawful unavailable reason for that family, for
example a captcha block with the pending queue named. The reason
is evidence, never a bypass: no challenge is solved or evaded
here, and no substitute record takes a family name.
"""
from restored_endpoint_families import DECISION_GROUPS, REGISTRY

__all__ = ["family_census", "census_alarms", "census_line"]


def _contribution_rows(verdicts):
    """Yield (family, contribution) from verdict reader rows."""
    for verdict in verdicts or []:
        if not isinstance(verdict, dict):
            continue
        rows = verdict.get("decision_source_contributions") or []
        if isinstance(rows, dict):
            rows = rows.get("contributions") or []
        for row in rows:
            if isinstance(row, dict) and row.get("family"):
                try:
                    value = float(row.get("contribution") or 0.0)
                except (TypeError, ValueError):
                    value = 0.0
                yield row["family"], value


def family_census(coverage, verdicts=None, events=None,
                  unavailable=None):
    """Census dict family -> present, consumed, affected counts.

    coverage: the coverage mapping from attach_restored_context.
    verdicts: final verdict rows carrying reader contribution rows.
    events: enriched events carrying restored context blocks.
    unavailable: family -> lawful unavailable reason string, named
    evidence for a zero, never a silent skip.
    """
    coverage = coverage or {}
    unavailable = unavailable or {}
    consumed = {family: 0 for family in REGISTRY}
    affected = {family: 0 for family in REGISTRY}
    for family, value in _contribution_rows(verdicts):
        if family in consumed:
            consumed[family] += 1
            if value != 0.0:
                affected[family] += 1
    # Context families: present on an event is arrival, not use.
    # Consumed only when a verdict carries an explicit reader marker
    # naming the family (written by the reading code path), never
    # from attachment or a copied context stamp alone.
    for verdict in verdicts or []:
        if not isinstance(verdict, dict):
            continue
        reads = verdict.get("endpoint_family_reads")
        if not isinstance(reads, (list, tuple)):
            continue
        for family in reads:
            if family in consumed and REGISTRY[family]["group"] not in DECISION_GROUPS:
                consumed[family] += 1
    census = {}
    for family, spec in REGISTRY.items():
        row = coverage.get(family) or {}
        census[family] = {
            "group": spec["group"],
            "present": int(row.get("present") or 0),
            "eligible": int(row.get("eligible") or 0),
            "consumed": consumed[family],
            "affected": affected[family],
            "missing_reasons": row.get("missing_reasons") or {},
            "unavailable_reason": unavailable.get(family),
        }
    return census


def census_alarms(census):
    """One named alarm per family consumed on zero fixtures.

    A recorded lawful unavailable reason silences only its own
    family. Every other silent zero is named, so a board can never
    ship thirteen dead families behind a green attachment count.
    """
    alarms = []
    for family in sorted(census or {}):
        row = census[family]
        if row["consumed"] == 0 and not row.get("unavailable_reason"):
            alarms.append(
                "%s consumed 0 of %d eligible fixtures "
                "(present %d, no lawful unavailable reason recorded)"
                % (family, row["eligible"], row["present"]))
    return alarms


def census_line(census):
    """One plain board-face line naming every family count."""
    parts = []
    for family in sorted(census or {}):
        row = census[family]
        part = ("%s present %d, consumed %d, affected %d of %d"
                % (family, row["present"], row["consumed"],
                   row["affected"], row["eligible"]))
        if row.get("unavailable_reason"):
            part += " (unavailable: %s)" % row["unavailable_reason"]
        parts.append(part)
    line = "Endpoint consumption census: " + "; ".join(parts) + "."
    alarms = census_alarms(census)
    if alarms:
        line += " Alarm: " + "; ".join(alarms) + "."
    return line
