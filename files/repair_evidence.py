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
- With --reaudit, a stale row is re-audited on the final pick
  itself (odds refresh after verification left 32 of 54 rows
  stale on odds alone on 18 Dec 2026, and 2 rows carried an
  audit of a replaced market). The fresh audit is stamped with
  the current market, outcome, specifier and odds; the old
  audit is kept under evidence_audit_superseded. A re-audit
  that fails leaves the row stale and downgraded, never fresh.
- A row with no audit, or with only a bound UNVERIFIABLE stub
  (22 Dec 2026: the Arbiter producer stamped its no-bound-audit
  status before any audit had run, and the stub blocked every
  slip leg), is re-audited the same way. A real UNVERIFIABLE
  audit with evidence stays blocked and is never re-audited.
- Idempotent: a second run changes nothing.

Usage:
  python3 repair_evidence.py verdicts.json \
      [--reference swapped_verdicts_2026-12-18.json] \
      [--reaudit --enrichment enrichment_v2.json] \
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


def _default_reaudit(verdict, enrichment=None):
    from engine.goal_verifier_evidence import audit_pick
    return audit_pick(verdict, enrichment)


def _is_audit_stub(audit):
    """True for a bound UNVERIFIABLE stamp with no audit behind it.

    22 Dec 2026: no evidence audit had run before the Arbiter
    producer, so it stamped its honest no-bound-audit status as a
    bound UNVERIFIABLE evidence_audit. The stamp names the exact
    leg, so binding read it as fresh and the stale-only re-audit
    never replaced it, and the audit bar then blocked every slip
    leg. A stub carries no evidence text, no flags and no
    recomputed probability. A real UNVERIFIABLE audit carries
    evidence and flags, stays blocked, and is never re-audited.
    """
    if not isinstance(audit, dict):
        return False
    if str(audit.get("verdict") or "").upper() != "UNVERIFIABLE":
        return False
    if audit.get("evidence") or audit.get("flags"):
        return False
    if audit.get("recomputed_prob") is not None:
        return False
    return audit.get("method") in (None, "no_bound_audit_for_exact_leg")


def _reaudit_row(v, reaudit_fn, enrichment, stats):
    """Fresh audit on the final pick. Returns True when stamped.

    A failure leaves the row exactly as blocked as it was, with
    the error named on the row. Nothing is forced supported.
    """
    gv = v.setdefault("goal_verifier", {})
    if not isinstance(gv, dict):
        gv = {}
        v["goal_verifier"] = gv
    record = (enrichment or {}).get(v.get("eventId"))
    try:
        fresh = reaudit_fn(v, record)
        if not isinstance(fresh, dict) or not fresh.get("verdict"):
            raise ValueError("re-audit returned no verdict")
    except Exception as exc:  # fail closed: stays blocked
        stats["reaudit_failed"] += 1
        gv["reaudit_error"] = "%s: %s" % (type(exc).__name__, exc)
        return False
    old = gv.get("evidence_audit")
    if isinstance(old, dict) and old:
        gv["evidence_audit_superseded"] = old
    gv.pop("reaudit_error", None)
    gv["evidence_audit"] = cg.stamp_evidence_audit(fresh, v)
    stats["reaudited"] += 1
    return True


def _binding_after_reaudit(v, fallback):
    if cg._audits(v):
        return cg.apply_evidence_binding(v)
    return fallback


def repair_verdicts(doc, reference_verdicts=None, reaudit_fn=None,
                    enrichment=None):
    """Return (repaired deep copy, stats). Picks never change.

    reaudit_fn(verdict, enrichment_record) re-audits a stale row
    on its final pick. enrichment maps eventId to record.
    """
    out = copy.deepcopy(doc)
    reference = {}
    for row in reference_verdicts or []:
        if isinstance(row, dict) and row.get("eventId"):
            reference[row["eventId"]] = row
    stats = {"selections": 0, "stale": 0, "unbound": 0,
             "downgraded": 0, "bound": 0, "no_audit": 0,
             "reaudited": 0, "reaudit_failed": 0}
    for v in _rows(out):
        if not isinstance(v, dict) or v.get("verdict") != "SELECTION":
            continue
        stats["selections"] += 1
        audits = cg._audits(v)
        if not audits:
            stats["no_audit"] += 1
            if reaudit_fn is None:
                v["evidence_audit_stale"] = False
                continue
            # No audit has judged this leg yet. A fresh audit is
            # the cure, never a free pass: without one the audit
            # bar cannot judge the leg at all.
            result = {"stale": True, "unbound": True, "downgraded": 0}
            _reaudit_row(v, reaudit_fn, enrichment, stats)
            result = _binding_after_reaudit(v, result)
            if result["stale"]:
                stats["stale"] += 1
            else:
                stats["bound"] += 1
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
        stub = any(_is_audit_stub(audit) for _name, audit in audits)
        if (result["stale"] or stub) and reaudit_fn is not None:
            if _reaudit_row(v, reaudit_fn, enrichment, stats):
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
    parser.add_argument("--reaudit", action="store_true",
                        help="re-audit stale rows on the final pick")
    parser.add_argument("--enrichment",
                        help="enrichment_v2.json for --reaudit")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    with open(args.verdicts, encoding="utf-8") as fh:
        doc = json.load(fh)
    reference = None
    if args.reference:
        with open(args.reference, encoding="utf-8") as fh:
            reference = _rows(json.load(fh))
    enrichment = None
    if args.enrichment:
        with open(args.enrichment, encoding="utf-8") as fh:
            raw = json.load(fh)
        if isinstance(raw, dict):
            enrichment = raw
        elif isinstance(raw, list):
            enrichment = {r["eventId"]: r for r in raw
                          if isinstance(r, dict) and r.get("eventId")}
    repaired, stats = repair_verdicts(
        doc, reference,
        reaudit_fn=_default_reaudit if args.reaudit else None,
        enrichment=enrichment)
    print(json.dumps(stats, sort_keys=True))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(repaired, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        print("wrote %s" % args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
