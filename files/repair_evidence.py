#!/usr/bin/env python3
"""Deterministic repair of evidence-audit binding on verdicts.json.

Existing boards carry no audited-selection stamp, so a final pick
changed after verification (board-gate fallthrough) inherits the
old audit label. On 18 Dec 2026 that left 94 of 147 selections
stale with evidence_audit_stale False, Kasimpasa corners carrying
a SUPPORTED audit of Away Team Or Over X.5 Yes.

Repair, without changing any pick:
- With a reference verdicts file (the post-verifier board, for
  example swapped_verdicts_<date>.json), stamp each audit with
  the reference selection it judged, then compare the exact key
  (market, outcome, specifier, odds) with the final selection.
- Without a reference, an unstamped audit is unbound: stale, and
  its label is downgraded. That is the honest state; no audited
  selection is invented.
- Stale or unbound SUPPORTED / WEAKLY_SUPPORTED reads
  UNVERIFIABLE (original kept under verdict_before_downgrade);
  NOT_SUPPORTED is kept. Gate labels follow the accepted label.
- Idempotent: a second run changes nothing.

Usage:
  python3 repair_evidence.py verdicts.json \
      [--reference swapped_verdicts_2026-12-18.json] \
      [--out verdicts_repaired.json]
Default output is stdout stats only; --out writes the repaired
document. The input file is never edited in place.
"""
import argparse
import copy
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import coherence_gate as cg


def _rows(doc):
    if isinstance(doc, dict):
        return doc.get("verdicts") or []
    return doc if isinstance(doc, list) else []


def repair_verdicts(doc, reference_verdicts=None):
    """Return (repaired deep copy, stats). Picks never change."""
    out = copy.deepcopy(doc)
    reference = {}
    for row in reference_verdicts or []:
        if isinstance(row, dict) and row.get("eventId"):
            reference[row["eventId"]] = row
    stats = {"selections": 0, "stale": 0, "unbound": 0,
             "downgraded": 0, "bound": 0, "no_audit": 0}
    for v in _rows(out):
        if not isinstance(v, dict) or v.get("verdict") != "SELECTION":
            continue
        stats["selections"] += 1
        audits = cg._audits(v)
        if not audits:
            stats["no_audit"] += 1
            v["evidence_audit_stale"] = False
            continue
        ref = reference.get(v.get("eventId"))
        if ref is not None:
            # The reference board is the selection the verifier
            # judged. Stamp only audits with no stamp yet, so a
            # rerun (or a future stamped board) is untouched.
            # A shipped swap's target audit judged the reference
            # pick; the original audit judged the swap origin.
            gv = v.get("goal_verifier") or {}
            origin = gv.get("swap") if isinstance(
                gv.get("swap"), dict) else None
            shipped_swap = bool(
                origin and gv.get("action") == "SWAP" and
                (origin.get("market"), origin.get("outcome"),
                 origin.get("specifier"))
                != (ref.get("market"), ref.get("outcome"),
                    ref.get("specifier")))
            for name, audit in audits:
                if cg._audit_key(audit) is not None:
                    continue
                if name == "swap_target_audit":
                    # Only a shipped swap proves the target was
                    # the reference pick. A reverted swap's target
                    # is not in the reference; leave it unbound
                    # rather than stamping a false key.
                    if shipped_swap:
                        cg.stamp_evidence_audit(audit, ref)
                elif shipped_swap:
                    cg.stamp_evidence_audit(
                        audit, dict(origin, eventId=v.get("eventId")))
                else:
                    cg.stamp_evidence_audit(audit, ref)
        result = cg.apply_evidence_binding(v)
        if result["stale"]:
            stats["stale"] += 1
        else:
            stats["bound"] += 1
        if result["unbound"]:
            stats["unbound"] += 1
        stats["downgraded"] += result["downgraded"]
    return out, stats


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("verdicts")
    parser.add_argument("--reference")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    with open(args.verdicts, encoding="utf-8") as fh:
        doc = json.load(fh)
    reference = None
    if args.reference:
        with open(args.reference, encoding="utf-8") as fh:
            reference = _rows(json.load(fh))
    repaired, stats = repair_verdicts(doc, reference)
    print(json.dumps(stats, sort_keys=True))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(repaired, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        print("wrote %s" % args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
