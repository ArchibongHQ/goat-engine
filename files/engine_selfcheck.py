#!/usr/bin/env python3
"""engine_selfcheck.py — the GOAT AI engine's internal self-check.

Phase 5 of the story-first redesign (10 Dec 2026): the standalone
Goal Verifier is gone. Its eleven files moved into ``files/engine/``
and are now engine-internal modules; THIS file is the engine's own
self-check entry point — the thing the daily crons, the checklist,
the board, the slips and post-booking verification all call now.
Nothing is left calling a deleted verifier file.

Flag: GOAT_PHASE5_VERIFIER_FOLDIN (default OFF).

- OFF: this CLI delegates to the moved ``engine.goal_verifier``
  entry point, unchanged apart from --promote (below).
- --promote (both flag paths, F-322): promotion is owned here.
  After a PASSING run only, the swapped board is promoted, then
  board-gated (board_gate.gate_board_file) and slips.json rebuilt
  from the gated board before report/book can consume it. A gate
  or rebuild failure quarantines slips.json and exits non-zero —
  swaps must never reintroduce a pick the merge-time gate cut.
- ON: the folded-in engine self-check runs (``args["phase5"]``):
  re-derivation from raw inputs only (F-229 order, no fallback to
  the engine's cited lambda pair), the rebuilt D10 evidence trail
  (raw fetches, never verdict fields), the "input absent means
  flag" rule with honest verified counts, the new M1 swap trigger
  (re-derivation mismatch beyond MISMATCH_BAR_PTS = 5.0 pts — set
  during this build from the 9 Dec board, see
  engine/phase5_checks.py for the number and the reasoning), S6 /
  pool gate / P1 / P3 as internal functions, WITHHELD triggering
  and promotion owned by the engine, C2 surfacing on every fixture
  where both views exist and are mappable, and the publication
  blocker always on (no --blocking opt-in: disagreement share above
  the 0.25 bar withholds the board).

D-03 is this blocker (the engine's self-check). D-04 holds: the
engine never removes a leg — swaps, corrections and labels only
(asserted before anything ships). D-05 (Tier 1 bypass) is NOT
decided here; Phase 9 re-examines it. No LLM call and no API call
goes into the re-derivation, the evidence audit, or the gates —
the LLM check is Phase 6, a separate advisory step.

Usage (same CLI as the old goal_verifier.py, plus --verify-codes):

  python3 engine_selfcheck.py --date <date> --run-dir <run folder>
      --verdicts <run folder>/verdicts.json
      --slips <run folder>/slips.json
      --events <run folder>/events.json
      --enrichment <run folder>/enrichment_v2.json
      --story-verdicts <run folder>/story_verdicts.json
      --consensus <run folder>/consensus_<date>.json
      --out-dir <run folder> --promote
  python3 engine_selfcheck.py --verify-codes --run-dir <run folder>
      --date <date>
"""

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

FLAG = "GOAT_PHASE5_VERIFIER_FOLDIN"


def phase5_verifier_foldin():
    """True when the folded-in engine self-check is on.

    GOAT_PHASE5_VERIFIER_FOLDIN env var (1/true/yes), default OFF.
    """
    return os.environ.get(FLAG, "").strip().lower() in ("1", "true", "yes")


def verdict_check_block(verdict):
    """The engine self-check block for one verdict (read accessor).

    The folded-in engine writes ``engine_selfcheck``; the old
    ``goal_verifier`` block is the fallback for boards built before
    the fold (and for the flag-OFF path, which writes it). Callers
    (slip eligibility, board evidence rendering) read through here
    so they never have to know which one a board carries.
    """
    if not isinstance(verdict, dict):
        return None
    block = verdict.get("engine_selfcheck")
    if isinstance(block, dict):
        return block
    return verdict.get("goal_verifier")


def verifier_reporting_counts(result):
    """Swap, correction, label and revert counts side by side.

    A headline of "0 corrections" must never ship without the revert
    count beside it: on 18 Dec 2026 the summary read 11 swaps,
    0 corrections, 75 labels while 67 legs had a swap reverted
    (mostly CONF_FORMULA_MISMATCH on the swap target). Reverts are
    counted from the leg reasons, which is where they are recorded;
    ``reverted_swaps`` is a separate id list and is reported as its
    own count, never merged into reverts."""
    result = result if isinstance(result, dict) else {}
    summary = result.get("summary") or {}
    legs = [leg for leg in (result.get("legs") or [])
            if isinstance(leg, dict)]
    actions = {}
    reverts = 0
    audit_verdicts = {}
    for leg in legs:
        gv = leg.get("goal_verifier") or {}
        action = gv.get("action")
        if action:
            actions[action] = actions.get(action, 0) + 1
        if "swap reverted" in str(gv.get("reason") or ""):
            reverts += 1
        verdict = (gv.get("evidence_audit") or {}).get("verdict")
        if verdict:
            audit_verdicts[verdict] = audit_verdicts.get(verdict, 0) + 1
    proposed = summary.get("swaps_proposed",
                           summary.get("swaps",
                                       actions.get("SWAP", 0)))
    reverted = summary.get(
        "swaps_reverted", len(result.get("reverted_swaps") or []))
    shipped = summary.get("swaps_shipped",
                          max(0, (proposed or 0) - (reverted or 0)))
    return {
        "swaps": proposed,
        "swaps_proposed": proposed,
        "swaps_shipped": shipped,
        "swaps_reverted": reverted,
        "corrections": summary.get("corrections", 0),
        "labels": summary.get("labels", actions.get("KEEP_LABELLED", 0)),
        "reverts": reverts,
        "reverted_swap_ids": len(result.get("reverted_swaps") or []),
        "keep": summary.get("keep", actions.get("KEEP", 0)),
        "actions": actions,
        "evidence_audit_verdicts": audit_verdicts,
    }


def verifier_verdict_word(swaps_proposed=0, swaps_shipped=0,
                          corrections=0, labels=0,
                          engine_mismatch=False,
                          unrepaired_hard_legs=0):
    """Board verdict word from shipped work, never proposed work.

    18 Dec 2026: 11 swaps proposed, all 11 reverted, 0 shipped,
    yet the result read PASS_WITH_SWAPS. A swap that did not
    ship cannot name the verdict; labels then name it."""
    if engine_mismatch:
        return "PASS_LABELLED", "ENGINE_MISMATCH"
    if swaps_shipped or corrections:
        return "PASS_WITH_SWAPS", None
    if labels or unrepaired_hard_legs:
        return "PASS_LABELLED", "METHOD_DISAGREEMENT"
    return "PASS", None


def format_verifier_counts(counts):
    """One line with every count, so none can be quoted alone."""
    return ("verifier counts: swaps proposed=%s shipped=%s "
            "reverted=%s corrections=%s labels=%s "
            "target-audit reverts=%s keep=%s"
            % (counts.get("swaps_proposed", counts.get("swaps")),
               counts.get("swaps_shipped"),
               counts.get("swaps_reverted",
                          counts.get("reverted_swap_ids")),
               counts.get("corrections"), counts.get("labels"),
               counts.get("reverts"), counts.get("keep")))


def evidence_key(event_id, market, specifier, outcome, odds=None):
    """Exact identity an evidence audit is bound to.

    Fixture, market, line (specifier), outcome and odds. A
    different line or price is a different bet, so total=0.5
    evidence never supports a total=1.5 pick."""
    try:
        odds = float(odds) if odds is not None else None
    except (TypeError, ValueError):
        odds = None
    return {"eventId": event_id,
            "market": str(market or "").strip(),
            "specifier": str(specifier or "").strip(),
            "outcome": str(outcome or "").strip(), "odds": odds}


def bind_evidence_audit(audit, event_id, market, specifier, outcome,
                        odds=None):
    """Stamp an evidence audit with the key it was computed for.

    Callers that run an evidence audit must bind it at creation;
    an audit with no key is unbound and its label is not accepted
    (see accepted_audit_label)."""
    if isinstance(audit, dict):
        key = evidence_key(event_id, market, specifier, outcome, odds)
        audit["evidence_key"] = key
        audit["audited_market"] = key["market"]
        audit["audited_outcome"] = key["outcome"]
        audit["audited_specifier"] = key["specifier"]
        audit["audited_odds"] = key["odds"]
    return audit


def _evidence_audit_of(verdict):
    # The folded engine_selfcheck block carries no evidence_audit;
    # the audit lives on goal_verifier. Check both, in that order,
    # or every live verdict reads as evidence missing.
    if not isinstance(verdict, dict):
        return None
    for block in (verdict.get("engine_selfcheck"),
                  verdict.get("goal_verifier")):
        if isinstance(block, dict):
            audit = block.get("evidence_audit")
            if isinstance(audit, dict):
                return audit
    return None


def evidence_binding_status(verdict):
    """Is the evidence audit bound to the shipped selection?

    Checked before any audit label is accepted. On 18 Dec 2026 the
    Kasimpasa corners pick carried a SUPPORTED audit computed for
    Away Team Or Over X.5 Yes (total=2.5) after the board gate
    replaced the selection, with evidence_audit_stale still False.
    A missing key is EVIDENCE_UNBOUND, a different key is
    EVIDENCE_KEY_MISMATCH; neither may support the shipped pick."""
    audit = _evidence_audit_of(verdict)
    current = evidence_key(
        verdict.get("eventId") if isinstance(verdict, dict) else None,
        verdict.get("market") if isinstance(verdict, dict) else None,
        verdict.get("specifier") if isinstance(verdict, dict) else None,
        verdict.get("outcome") if isinstance(verdict, dict) else None,
        verdict.get("odds") if isinstance(verdict, dict) else None)
    if audit is None:
        return {"bound": False, "status": "EVIDENCE_MISSING",
                "current_key": current, "audited_key": None}
    audited = audit.get("evidence_key")
    if not isinstance(audited, dict):
        if audit.get("audited_market"):
            audited = {"eventId": audit.get("audited_eventId"),
                       "market": audit.get("audited_market"),
                       "specifier": audit.get("audited_specifier"),
                       "outcome": audit.get("audited_outcome"),
                       "odds": audit.get("audited_odds")}
        else:
            return {"bound": False, "status": "EVIDENCE_UNBOUND",
                    "current_key": current, "audited_key": None}
    audited = evidence_key(audited.get("eventId"), audited.get("market"),
                           audited.get("specifier"),
                           audited.get("outcome"),
                           audited.get("odds"))
    bound = audited == current
    return {"bound": bound,
            "status": "BOUND" if bound else "EVIDENCE_KEY_MISMATCH",
            "current_key": current, "audited_key": audited}


def accepted_audit_label(verdict):
    """Audit label after the evidence key check, never before it.

    Unbound or mismatched evidence cannot support a pick, so a
    stale SUPPORTED reads UNVERIFIABLE and cannot travel with a
    replacement pick. A stored NOT_SUPPORTED is kept: dropping a
    negative warning because its key is missing would hide risk,
    and audit_supported is False either way."""
    stored = (_evidence_audit_of(verdict) or {}).get("verdict")
    if not evidence_binding_status(verdict)["bound"]:
        return "NOT_SUPPORTED" if stored == "NOT_SUPPORTED" \
            else "UNVERIFIABLE"
    return stored or "UNVERIFIABLE"


def support_composition(slips, verdicts):
    """Exact evidence support counts for the final slips.

    Each slip leg counts once, judged on the verdict row for its
    fixture. The accepted audit label is bound to the exact leg
    first, so stale SUPPORTED evidence reads UNVERIFIABLE.
    audit_not_supported_label counts the printed gate label
    separately, because a NOT_SUPPORTED audit and the gate label
    are related but not identical records. Under C-plus these
    counts label and penalty rank legs. They never remove a leg
    by themselves, and supported-only is not approved.
    """
    by_event = {}
    for verdict in verdicts or []:
        if isinstance(verdict, dict) and verdict.get("eventId"):
            by_event[str(verdict["eventId"])] = verdict
    if isinstance(slips, dict):
        slip_rows = slips.get("slips") or []
    else:
        slip_rows = slips or []
    out = {}
    for slip in slip_rows:
        if not isinstance(slip, dict):
            continue
        name = str(slip.get("name") or slip.get("display")
                   or slip.get("key") or "unnamed slip")
        counts = {"legs": 0, "supported": 0,
                  "weakly_supported": 0, "unverifiable": 0,
                  "not_supported": 0,
                  "audit_not_supported_label": 0,
                  "missing_verdict": 0, "leg_mismatch": 0}
        for leg in slip.get("legs") or []:
            counts["legs"] += 1
            event_id = None
            if isinstance(leg, dict):
                event_id = leg.get("eventId") or leg.get("event_id")
            verdict = by_event.get(str(event_id)) if event_id else None
            if verdict is None:
                counts["missing_verdict"] += 1
                continue
            # A slip leg can be an alternative market for the
            # fixture. It must not inherit the final pick audit.
            # Use the leg own verifier audit when it binds to
            # this exact leg, else the verdict audit only when
            # the leg is the verdict pick, else unverifiable.
            leg_market = leg.get("market") or leg.get("market_name")
            leg_key = (leg_market,
                       str(leg.get("specifier") or ""),
                       leg.get("outcome"))
            label = None
            leg_audit = ((leg.get("goal_verifier") or {})
                         .get("evidence_audit") or {})
            if leg_audit and (
                    leg_audit.get("audited_market"),
                    str(leg_audit.get("audited_specifier") or ""),
                    leg_audit.get("audited_outcome")) == leg_key:
                label = (leg_audit.get("accepted_verdict")
                         or leg_audit.get("verdict"))
            elif not leg_market or leg_key == (
                    verdict.get("market"),
                    str(verdict.get("specifier") or ""),
                    verdict.get("outcome")):
                label = accepted_audit_label(verdict)
            else:
                counts["leg_mismatch"] += 1
                label = "UNVERIFIABLE"
            key = {"SUPPORTED": "supported",
                   "WEAKLY_SUPPORTED": "weakly_supported",
                   "UNVERIFIABLE": "unverifiable",
                   "NOT_SUPPORTED": "not_supported"}.get(
                       label, "unverifiable")
            counts[key] += 1
            gate_labels = (leg.get("gate_labels")
                           or verdict.get("gate_labels") or [])
            if "audit_not_supported" in gate_labels:
                counts["audit_not_supported_label"] += 1
        out[name] = counts
    return out


def corners_slip_eligibility_data(verdict):
    """Corners slip eligibility data, exposed for the slip builder.

    This does not freeze corners and does not change slip_eligible.
    It exposes the two facts a corners gate needs: whether the
    accepted audit label is SUPPORTED, and whether the corners
    lambda has a recorded source. lambda_sourced is False on a
    LAMBDA_NO_SOURCE flag, True only when a lambda_source is
    recorded, and None when neither is present (unknown, not
    sourced). On 18 Dec 2026 Cardiff Met and Briton Ferry were
    NOT_SUPPORTED, Cardiff Met also LAMBDA_NO_SOURCE, and Kasimpasa
    was SUPPORTED only on evidence bound to a different market."""
    verdict = verdict if isinstance(verdict, dict) else {}
    market = str(verdict.get("market") or "")
    is_corners = (verdict.get("market_family") == "corners"
                  or "corner" in market.lower())
    audit = _evidence_audit_of(verdict) or {}
    flags = audit.get("flags") or []
    lambda_source = (audit.get("lambda_source")
                     or verdict.get("corners_lambda_source")
                     or verdict.get("lambda_source"))
    if "LAMBDA_NO_SOURCE" in flags:
        lambda_sourced = False
    elif lambda_source:
        lambda_sourced = True
    else:
        lambda_sourced = None
    binding = evidence_binding_status(verdict)
    label = accepted_audit_label(verdict)
    audit_supported = label == "SUPPORTED"
    reasons = []
    if not binding["bound"]:
        reasons.append(binding["status"])
    if not audit_supported:
        reasons.append("audit_not_supported:%s" % label)
    if lambda_sourced is not True:
        reasons.append("lambda_not_sourced")
    return {
        "is_corners": is_corners,
        "audit_label": label,
        "stored_audit_label": audit.get("verdict"),
        "audit_supported": audit_supported,
        "lambda_sourced": lambda_sourced,
        "lambda_source": lambda_source,
        "evidence_bound": binding["bound"],
        "evidence_status": binding["status"],
        "slip_eligibility_data_complete": bool(
            is_corners and audit_supported and lambda_sourced is True
            and binding["bound"]),
        "reasons": reasons,
    }


def _load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _base_slip_name(name):
    """Slip name without achieved odds or leg count suffixes.

    The slips record renames a category to what it achieved,
    for example Long 50 with achieved odds in brackets,
    while the codes record keeps the base name. Both names
    are the same slip and verification must judge them as
    one, or an empty recorded no code outcome reads as a
    missing code and an orphan at the same time.
    """
    text = str(name or "")
    text = re.sub(r" \(achieved [0-9.]+ odds\)$", "", text)
    text = re.sub(r" \([0-9]+ legs\)$", "", text)
    return text


def verify_booked_codes(run_dir, date):
    """Post-booking verification, engine-owned (Phase 5, step 7).

    Offline and deterministic: no network, no booking call. Loads
    codes.json, slips.json and verdicts.json from the run folder and
    checks that every booked code matches the board it was booked
    from: every slips[] entry has its code in the map, no orphan
    codes, every slip leg's eventId is on the board with the same
    market/outcome, and no leg was dropped between board and code.
    Returns (ok, problems, detail). A mismatch is a loud failure,
    never a silent pass.
    """
    problems = []
    detail = {"date": date, "run_dir": run_dir}
    try:
        codes_doc = _load_json(os.path.join(run_dir, "codes.json"))
    except Exception as exc:
        return False, ["codes.json unreadable: %s" % exc], detail
    try:
        slips_doc = _load_json(os.path.join(run_dir, "slips.json"))
    except Exception as exc:
        return False, ["slips.json unreadable: %s" % exc], detail
    try:
        verdicts_doc = _load_json(os.path.join(run_dir, "verdicts.json"))
    except Exception as exc:
        return False, ["verdicts.json unreadable: %s" % exc], detail
    codes_map = codes_doc.get("codes", codes_doc) \
        if isinstance(codes_doc, dict) else {}
    if not isinstance(codes_map, dict):
        return False, ["codes.json 'codes' is not an object"], detail
    slips = slips_doc.get("slips", slips_doc) if isinstance(slips_doc, dict) else slips_doc
    if not isinstance(slips, list):
        return False, ["slips.json has no slips list"], detail
    verdicts = verdicts_doc if isinstance(verdicts_doc, list) else verdicts_doc.get("verdicts", [])
    by_id = {}
    for v in verdicts:
        if isinstance(v, dict) and v.get("eventId"):
            by_id[v["eventId"]] = v
    detail["slips_checked"] = len(slips)
    detail["verdicts"] = len(by_id)
    # codes.json carries both a display-name map (renamed categories
    # like "9.59 odds") and slips[] with stable category -> code.
    # Resolve by category first; display/name map is the fallback.
    code_by_category = {}
    for centry in codes_doc.get("slips") or []:
        if isinstance(centry, dict) and centry.get("category") and centry.get("code"):
            code_by_category[centry["category"]] = centry["code"]
    # F-361: an explicit "" in the codes map plus a booking_<date>.json
    # entry with no code is a RECORDED no-code outcome (empty slip,
    # faithful drop, never-rebook with no standing code -- reason in
    # the booking entry's error/note, disclosed on the board), not a
    # missing code. 14 Dec xG 10 + Overnight failed this check, the
    # book stage recorded failed, and deliver/main recording never
    # happened although 12 codes were reload-verified. Absent from
    # codes map or booking record still fails loudly below.
    recorded_no_code = set()
    try:
        booking_doc = _load_json(os.path.join(
            run_dir, "booking_%s.json" % date))
    except Exception:
        booking_doc = {}
    for bname, bentry in ((booking_doc.get("slips") or {}).items()
                          if isinstance(booking_doc, dict) else []):
        if isinstance(bentry, dict) and not bentry.get("code"):
            recorded_no_code.add(bname)
            for key in ("category", "display_name"):
                if bentry.get(key):
                    recorded_no_code.add(bentry[key])
        # A minted code the booker itself recorded unverified,
        # trimmed on reload or in error can never pass post-
        # booking verification. On 24 Dec 2026 the Lottery code
        # read STILL trimmed in the booking record and this
        # check still reported zero problems, because it never
        # read the booking entry verified flag.
        if isinstance(bentry, dict) and bentry.get("code") and (
                bentry.get("verified") is False
                or bentry.get("error")):
            problems.append(
                "slip %r code %s is unverified in the booking "
                "record (%s); trimmed or unproven codes never "
                "ship as verified"
                % (bname, bentry.get("code"),
                   bentry.get("error") or "verified is false"))
    for entry in slips:
        if not isinstance(entry, dict):
            problems.append("slips[] entry is not an object")
            continue
        name = entry.get("category") or entry.get("display_name") or entry.get("name")
        code = (code_by_category.get(entry.get("category"))
                or codes_map.get(entry.get("display_name"))
                or codes_map.get(entry.get("name"))
                or codes_map.get(name))
        if entry.get("category") == "singles_basket":
            _singles = [v for k, v in code_by_category.items()
                        if str(k).startswith("singles_basket_") and v]
            if _singles and len(set(_singles)) == len(_singles) \
                    and len(_singles) == len(entry.get("legs") or []):
                code = _singles[0]
        if name is None:
            problems.append("slips[] entry has no category/display_name")
        elif not code:
            names = {entry.get("category"), entry.get("display_name"),
                     entry.get("name"),
                     _base_slip_name(entry.get("display_name")),
                     _base_slip_name(entry.get("name"))} - {None, ""}
            explicit_empty = any(
                n in codes_map and not codes_map[n] for n in names) or any(
                not v and _base_slip_name(k) in
                {_base_slip_name(n) for n in names}
                for k, v in codes_map.items()) or (
                entry.get("category") == "singles_basket"
                and not codes_map.get(
                    "Singles Basket (separate codes)"))
            if not (explicit_empty and names & recorded_no_code):
                problems.append("slip %r has no code in codes.json" % name)
        legs = entry.get("legs") or []
        for leg in legs:
            if not isinstance(leg, dict):
                problems.append("slip %r: leg is not an object" % name)
                continue
            eid = leg.get("eventId") or leg.get("event_id")
            if not eid:
                problems.append("slip %r: leg has no eventId" % name)
                continue
            verdict = by_id.get(eid)
            if verdict is None:
                problems.append(
                    "slip %r: leg %s is not on the board (dropped leg)"
                    % (name, eid))
                continue
            # F-348: a labelled/slip-ineligible selection must never
            # be in a booked slip, whatever its market/outcome match.
            if verdict.get("slip_eligible") is False:
                problems.append(
                    "slip %r: leg %s is slip-ineligible (labels=%s) "
                    "but booked" % (name, eid,
                                    verdict.get("gate_labels")))
            # Alternative-market legs (family best-line, Tier 1
            # synthetic Over 1.5) deliberately differ from the
            # verdict's final selection — verify them against their
            # recorded source, not the final market.
            sourced = str(leg.get("sourced_from") or "")
            if sourced.startswith(("family_best_line:",
                                    "family_priced_line:")):
                fam = sourced.split(":", 1)[1]
                entry = ((verdict.get("evaluated_families") or {})
                         .get(fam) or {})
                line = entry.get("best_line") or {}
                if sourced.startswith("family_priced_line:"):
                    line = {}
                    for slot in ("lines", "priced_lines",
                                 "evaluated_lines", "candidates"):
                        for row in entry.get(slot) or []:
                            if isinstance(row, dict) and (
                                    row.get("market")
                                    == leg.get("market")
                                    and str(row.get("specifier")
                                            or "")
                                    == str(leg.get("specifier")
                                           or "")
                                    and row.get("outcome")
                                    == leg.get("outcome")):
                                line = row
                                break
                        if line:
                            break
                for key in ("market", "outcome"):
                    want, got = leg.get(key), line.get(key)
                    if want is not None and got is not None and want != got:
                        problems.append(
                            "slip %r: leg %s %s mismatch (code says %r, "
                            "best_line says %r)" % (name, eid, key, want, got))
                continue
            if sourced == "tier1_calibrated_pool":
                if leg.get("market") != "Over/Under" or leg.get("outcome") != "Over 1.5":
                    problems.append(
                        "slip %r: leg %s tier1 leg is not Over/Under "
                        "Over 1.5 (%r %r)" % (name, eid, leg.get("market"),
                                              leg.get("outcome")))
                continue
            for key in ("market", "outcome"):
                want = leg.get(key)
                got = verdict.get(key)
                if want is not None and got is not None and want != got:
                    problems.append(
                        "slip %r: leg %s %s mismatch (code says %r, "
                        "board says %r)" % (name, eid, key, want, got))
    mapped_names = set()
    for entry in slips:
        if isinstance(entry, dict):
            if entry.get("display_name"):
                mapped_names.add(entry["display_name"])
            if entry.get("category"):
                mapped_names.add(entry["category"])
            if entry.get("name"):
                mapped_names.add(entry["name"])
    for centry in codes_doc.get("slips") or []:
        if isinstance(centry, dict) and centry.get("display_name"):
            mapped_names.add(centry["display_name"])
    mapped_names.update(_base_slip_name(name)
                        for name in list(mapped_names))
    for name, code in codes_map.items():
        if name == "Singles Basket (separate codes)":
            continue
        if not code:
            # An empty code is a recorded no code outcome,
            # never an orphan code. The missing code check
            # above already fails a slip with legs and no
            # recorded outcome.
            continue
        if name not in mapped_names:
            problems.append("codes.json entry %r has no slips[] entry "
                            "(orphan code)" % name)
    detail["problems"] = len(problems)
    return (not problems), problems, detail


COVERAGE_LAWFUL_EXCEPTIONS = (
    "odds_stale_no_reprice", "kickoff_buffer", "market_gone",
    "no_bet", "cutoff_missing", "signed_final_lottery_fence_exception",
    "signed_final_lottery_capacity_exception")


def _board_coverage_snapshot(run_dir, verdicts_path, slips_path):
    """Nonempty categories, total legs and covered signed finals.

    Read-only evidence for the promote_and_gate coverage regression
    guard. Missing or unreadable files count as zero so a forced
    emptiness cannot hide behind a loader error.
    """
    def _load(path):
        try:
            with open(path, encoding="utf-8") as handle:
                return json.load(handle)
        except Exception:
            return {}
    vdoc = _load(verdicts_path)
    vrows = vdoc.get("verdicts") if isinstance(vdoc, dict) else vdoc
    vrows = vrows if isinstance(vrows, list) else []
    sdoc = _load(slips_path)
    slips = sdoc.get("slips") if isinstance(sdoc, dict) else sdoc
    slips = slips if isinstance(slips, list) else []
    finals = {v.get("eventId") for v in vrows
              if isinstance(v, dict)
              and v.get("verdict") == "SELECTION"}
    nonempty = 0
    legs = 0
    covered = set()
    for entry in slips:
        if not isinstance(entry, dict):
            continue
        rows = entry.get("legs") or []
        if rows:
            nonempty += 1
            legs += len(rows)
        for leg in rows:
            if isinstance(leg, dict) and leg.get("eventId") in finals:
                covered.add(leg.get("eventId"))
    return {"nonempty": nonempty, "legs": legs,
            "covered_finals": sorted(covered), "verdicts": vrows}


def _coverage_regression_reasons(before, after):
    """Named reasons when coverage fell with no lawful exception."""
    reasons = []
    if before["nonempty"] > 0 and after["nonempty"] == 0:
        reasons.append("nonempty categories fell from %d to 0"
                       % before["nonempty"])
    if before["legs"] > 0 and after["legs"] == 0:
        reasons.append("total legs fell from %d to 0"
                       % before["legs"])
    by_id = {v.get("eventId"): v for v in after.get("verdicts") or []
             if isinstance(v, dict)}
    lost = []
    for eid in before["covered_finals"]:
        if eid in after["covered_finals"]:
            continue
        v = by_id.get(eid) or {}
        lawful = (
            (v.get("verdict") == "NO_BET"
             and str(v.get("no_bet_reason") or "").strip())
            or str(v.get("coverage_exception") or "") in
            COVERAGE_LAWFUL_EXCEPTIONS)
        if not lawful:
            lost.append(eid)
    if lost:
        reasons.append("covered finals lost without lawful exception: %s"
                       % ", ".join(lost))
    return reasons


def _quarantine_stale_slips(run_dir, prefix=""):
    """Move slips.json aside so nothing can book a stale board."""
    slips = os.path.join(run_dir, "%sslips.json" % prefix)
    if os.path.exists(slips):
        os.replace(slips, slips + ".pre-gate-stale")


def promote_and_gate(run_dir, date, prefix=""):
    """Promote the swapped board, then board-gate it (F-322).

    The merge-time gate runs before this self-check, so its swaps
    promoted picks the gate had already cut (11 Dec 2026 fresh
    board: first booking, then validator R27 27 FAIL, gate
    re-applied by hand, slips rebuilt, re-booked). Promotion now
    always re-gates verdicts.json before anything downstream sees
    it, and rebuilds slips.json from the gated board when gating
    changed a selection. Fail-closed: a gate error or a failed
    slips rebuild quarantines slips.json and raises, so no caller
    can book the ungated swapped board."""
    from engine import goal_verifier as _gv
    verdicts_path = os.path.join(run_dir, "%sverdicts.json" % prefix)
    slips_path = os.path.join(run_dir, "%sslips.json" % prefix)
    baseline = _board_coverage_snapshot(
        run_dir, verdicts_path, slips_path)

    def _guard_coverage(stage):
        now = _board_coverage_snapshot(
            run_dir, verdicts_path, slips_path)
        reasons = _coverage_regression_reasons(baseline, now)
        if reasons:
            _quarantine_stale_slips(run_dir, prefix)
            raise RuntimeError(
                "slips coverage regression at %s: %s - slips "
                "quarantined, board must not be booked"
                % (stage, "; ".join(reasons)))
        return now

    result = _gv.promote_swapped_board(run_dir, date, prefix=prefix)
    _guard_coverage("promotion")
    if prefix == "early_":
        # The early board's gate + supported-only slip rebuild is
        # merge_early.py rebuild: it re-gates early_verdicts.json
        # (now carrying goal_verifier blocks) before writing
        # early_slips.json. Running it here means a promoted early
        # board can never sit with pre-verifier slips if the caller
        # forgets the rebuild step. Fail closed on any error.
        builder = os.path.join(HERE, "merge_early.py")
        if not os.path.isfile(builder):
            builder = os.path.join(run_dir, "merge_early.py")
        env = dict(os.environ, GOAT_RUN_DIR=run_dir, GOAT_RUN_DATE=date)
        proc = subprocess.run(
            [sys.executable, builder, "rebuild"], cwd=run_dir, env=env,
            capture_output=True, text=True)
        if proc.returncode != 0:
            _quarantine_stale_slips(run_dir, prefix)
            raise RuntimeError(
                "early slip rebuild after promotion failed (exit %s): "
                "%s — early slips quarantined, board must not be booked"
                % (proc.returncode,
                   (proc.stdout + proc.stderr)[-1000:]))
        _guard_coverage("slips rebuild")
        print("engine_selfcheck: early board promoted and rebuilt "
              "(supported legs only)")
        return result
    verdicts_path = os.path.join(run_dir, "verdicts.json")
    try:
        import board_gate
        report = board_gate.gate_board_file(
            verdicts_path, run_dir=run_dir,
            report_path=os.path.join(
                run_dir, "board_gate_post_selfcheck.json"))
    except Exception as exc:
        _quarantine_stale_slips(run_dir)
        raise RuntimeError(
            "post-self-check board gate failed (%s) - promoted board "
            "must not reach slips or booking" % exc)
    _guard_coverage("board gate")
    print("engine_selfcheck: post-self-check board gate: %s"
          % report["counts"])
    # F-348: slips built before labelling can hold slip-ineligible
    # legs even when gating changed nothing. That inconsistency
    # (validator R30) forces a slips rebuild too — labelled legs
    # must never reach booking.
    _ineligible_in_slips = False
    try:
        _verdicts = _load_json(verdicts_path)
        _vs = (_verdicts.get("verdicts") if isinstance(_verdicts, dict)
               else _verdicts) or []
        _ineligible = {v.get("eventId") for v in _vs
                       if isinstance(v, dict)
                       and v.get("slip_eligible") is False}
        _slips_doc = _load_json(os.path.join(run_dir, "slips.json"))
        _slips = (_slips_doc.get("slips") if isinstance(_slips_doc, dict)
                  else _slips_doc) or []
        _ineligible_in_slips = any(
            isinstance(leg, dict)
            and leg.get("eventId") in _ineligible
            for entry in _slips if isinstance(entry, dict)
            for leg in (entry.get("legs") or []))
    except Exception:
        _ineligible_in_slips = False
    if _ineligible_in_slips:
        print("engine_selfcheck: slips hold slip-ineligible legs "
              "(F-348) — rebuilding slips from the gated board")
    if report.get("changed") or _ineligible_in_slips:
        builder = os.path.join(run_dir, "build_report.py")
        if not os.path.isfile(builder):
            builder = os.path.join(HERE, "build_report.py")
        proc = subprocess.run(
            [sys.executable, builder, "--slips-only"],
            cwd=run_dir, capture_output=True, text=True)
        if proc.returncode != 0:
            _quarantine_stale_slips(run_dir)
            raise RuntimeError(
                "slips rebuild after post-self-check board gate "
                "failed (exit %s): %s — stale slips quarantined, "
                "board must not be booked"
                % (proc.returncode,
                   (proc.stdout + proc.stderr)[-1000:]))
        print("engine_selfcheck: slips.json rebuilt from the gated "
              "board")
    _guard_coverage("slips rebuild")
    return result


# Snapshot coherence (14 Dec 2026 an-verifier HARD withhold):
# verdict prices refreshed late morning were D8-checked against a
# 01:25 WAT events.json payload, so 57 moved prices read as
# fabricated and the systemic cap withheld a coherent board. The
# refresh now writes events_fresh_<date>.json (exact payloads
# priced from); this entry point points --events at that snapshot
# when it exists, and fails closed with a named SNAPSHOT_MISMATCH
# when a verdict's odds_check.checked_at is materially newer than
# the snapshot timestamp for its fixture -- instead of emitting
# misleading D8s. D8 tolerance and hard status are unchanged: a
# price absent from its OWN snapshot still hard-fails.
SNAPSHOT_MISMATCH_TOLERANCE_SECONDS = 300


def _parse_ts(text):
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def fresh_snapshot_path(run_dir, date, events_path=None):
    """events_fresh_<date>.json beside the run/events, or None."""
    candidates = []
    if run_dir and date:
        candidates.append(os.path.join(
            run_dir, "events_fresh_%s.json" % date))
    if events_path and date:
        candidates.append(os.path.join(
            os.path.dirname(os.path.abspath(events_path)),
            "events_fresh_%s.json" % date))
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
    return None


def resolve_events_arg(argv):
    """Point --events at the fresh snapshot when one exists.

    Only a default events name is rewritten: events.json for the
    main pass, early_events.json / early_events_enriched.json for
    the early pass (23 Dec 2026: the early default was left pointing
    at the stale enriched payload, so a fresh-priced 1.34 was
    D8-checked against the captured 1.32 and read as fabricated).
    An explicit --events naming anything else is the caller's
    choice and is left alone (the coherence preflight still guards
    it). Returns (argv, snapshot_path_or_None)."""
    events = _arg_value(argv, "--events")
    if not events or os.path.basename(events) not in (
            "events.json", "early_events.json",
            "early_events_enriched.json"):
        return argv, None
    snapshot = fresh_snapshot_path(
        _arg_value(argv, "--run-dir"), _arg_value(argv, "--date"),
        events)
    if not snapshot or os.path.abspath(snapshot) == os.path.abspath(events):
        return argv, None
    out = list(argv)
    out[out.index("--events") + 1] = snapshot
    return out, snapshot


def snapshot_coherence_problems(verdicts_path, events_path):
    """Named mismatch problems, [] when coherent/uncheckable.

    Per SELECTION: odds_check.checked_at must not be materially
    newer than the fixture's snapshot timestamp
    (snapshot_retrieved_at, else odds.retrieved_at). A fresh-source
    check with no snapshot timestamp at all is a mismatch. Files
    that cannot be loaded return [] -- the verifier's own strict
    loaders report those; this preflight only adds the coherence
    verdict on inputs it can actually read."""
    try:
        verdicts_doc = _load_json(verdicts_path)
        events_doc = _load_json(events_path)
    except Exception:
        return []
    verdicts = (verdicts_doc.get("verdicts")
                if isinstance(verdicts_doc, dict) else verdicts_doc)
    events = (events_doc.get("events")
              if isinstance(events_doc, dict) else events_doc)
    if not isinstance(verdicts, list) or not isinstance(events, list):
        return []
    snapshot_at = {}
    for event in events:
        if not isinstance(event, dict) or not event.get("eventId"):
            continue
        stamp = event.get("snapshot_retrieved_at") or (
            (event.get("odds") or {}).get("retrieved_at")
            if isinstance(event.get("odds"), dict) else None)
        snapshot_at[event["eventId"]] = _parse_ts(stamp)
    problems = []
    for verdict in verdicts:
        if not isinstance(verdict, dict) \
                or verdict.get("verdict") != "SELECTION":
            continue
        check = verdict.get("odds_check") or {}
        checked_at = _parse_ts(check.get("checked_at"))
        if checked_at is None:
            continue
        event_id = verdict.get("eventId")
        if event_id not in snapshot_at:
            continue  # phantom fixture: D9's verdict, not this one
        stamp = snapshot_at[event_id]
        source = str(check.get("odds_source") or "")
        if stamp is None:
            if source.startswith("book_fresh"):
                problems.append(
                    "%s: odds checked %s from %s but the events "
                    "snapshot carries no timestamp for this fixture"
                    % (event_id, check.get("checked_at"), source))
            continue
        lag = (checked_at - stamp).total_seconds()
        if lag > SNAPSHOT_MISMATCH_TOLERANCE_SECONDS:
            problems.append(
                "%s: odds checked %s but snapshot retrieved %s "
                "(%.1f hours stale) -- D8 would compare a fresh "
                "price against a stale payload"
                % (event_id, check.get("checked_at"),
                   stamp.isoformat(), lag / 3600.0))
    return problems


def _arg_value(argv, name):
    for i, token in enumerate(argv):
        if token == name and i + 1 < len(argv):
            return argv[i + 1]
    return None


def _ledger_gate(run_dir):
    """Write+validate broad consumption ledger into run_dir (fail closed)."""
    try:
        import consumption_ledger as _cl
        out = (os.path.join(run_dir, "consumption_ledger.json")
               if run_dir else None)
        payload, problems = _cl.write_broad_ledger(
            os.path.dirname(os.path.abspath(__file__)), out_path=out)
        print("engine_selfcheck: " + _cl.broad_summary_line(payload, problems))
        if problems:
            print("engine_selfcheck: consumption ledger unexplained: %s"
                  % "; ".join(str(x) for x in problems[:10]))
            return 2
    except Exception as exc:
        print("engine_selfcheck: consumption ledger failed: %s" % exc)
        return 2
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--verify-codes" in argv:
        run_dir = None
        date = None
        i = 0
        while i < len(argv):
            if argv[i] == "--run-dir" and i + 1 < len(argv):
                run_dir = argv[i + 1]
                i += 2
            elif argv[i] == "--date" and i + 1 < len(argv):
                date = argv[i + 1]
                i += 2
            else:
                i += 1
        if not run_dir or not date:
            print("usage: engine_selfcheck.py --verify-codes "
                  "--run-dir DIR --date YYYY-MM-DD")
            return 2
        ok, problems, detail = verify_booked_codes(run_dir, date)
        print("engine_selfcheck: post-booking verify: %d slip(s), "
              "%d verdict(s), %d problem(s)"
              % (detail.get("slips_checked", 0),
                 detail.get("verdicts", 0), len(problems)))
        for problem in problems:
            print("  FAIL: %s" % problem)
        print("RESULT: %s" % ("PASS" if ok else "FAIL"))
        return 0 if ok else 1
    from engine import goal_verifier as _gv
    # --promote is owned here on BOTH flag paths (F-322): the swapped
    # board is promoted only after a PASSING run, then board-gated
    # and slips rebuilt before any downstream step can book it. The
    # flag is stripped before delegating so the verifier itself
    # never promotes an ungated board.
    promote = "--promote" in argv
    run_dir = _arg_value(argv, "--run-dir")
    date = _arg_value(argv, "--date")
    argv, snapshot = resolve_events_arg(argv)
    if snapshot:
        print("engine_selfcheck: --events pointed at fresh "
              "snapshot %s (snapshot coherence)" % snapshot)
    verdicts_path = _arg_value(argv, "--verdicts")
    events_path = _arg_value(argv, "--events")
    if verdicts_path and events_path:
        problems = snapshot_coherence_problems(
            verdicts_path, events_path)
        if problems:
            print("engine_selfcheck: SNAPSHOT_MISMATCH -- "
                  "fail-closed, self-check not run, nothing "
                  "promoted (%d fixture(s)):" % len(problems))
            for problem in problems[:10]:
                print("  SNAPSHOT_MISMATCH: %s" % problem)
            return 2
    if promote and (not run_dir or not date):
        print("engine_selfcheck: --promote needs --run-dir and --date")
        return 2
    inner = [a for a in argv if a != "--promote"] if promote else argv
    # Snapshot any existing self-check result before the verifier
    # runs, so a stale passing file from an earlier run on the
    # same date can never receive a fresh producer stamp.
    _result_before = None
    if run_dir and date:
        _prefix_before = ("early_" if os.path.basename(
            verdicts_path or "").startswith("early_") else "")
        _path_before = os.path.join(
            run_dir, "%sengine_selfcheck_result_%s.json"
            % (_prefix_before, date))
        try:
            with open(_path_before, "rb") as _handle:
                _result_before = _handle.read()
        except OSError:
            _result_before = None
    if not phase5_verifier_foldin():
        # Flag OFF: the moved verifier, unchanged apart from promote.
        rc = _gv.main(inner)
    else:
        # Flag ON: the folded-in engine self-check.
        args = _gv.parse_args(inner)
        if args is None:
            return 2
        if args.get("stage") == "p3":
            try:
                params = _gv.load_params(args["verifier_params"])
            except ValueError as exc:
                print("engine_selfcheck: %s" % exc)
                return 2
            rc = _gv.run_p3(args, params,
                            _gv._now_iso(args["fixed_timestamp"]))
            return _ledger_gate(run_dir) if rc == 0 else rc
        if not args["date"] or not args["run_dir"] \
                or not args["verdicts"] or not args["slips"] \
                or not args["events"] or not args["enrichment"]:
            # Same usage failure as the old entry point.
            return _gv.main(inner)
        args["phase5"] = True
        try:
            params = _gv.load_params(args["verifier_params"])
        except ValueError as exc:
            print("engine_selfcheck: %s" % exc)
            return 2
        rc = _gv.run_goal_verifier(
            args, params, _gv._now_iso(args["fixed_timestamp"]))
    # Producer stamping phase one (lane 133): record the exact
    # self-check result file this invocation wrote, pass or
    # fail, completed to agreement shape from its real fields.
    # An unchanged file is a stale result from an earlier run
    # and is never stamped.
    if run_dir and date:
        try:
            import generation_producers as _generation_producers
            _prefix = ("early_" if os.path.basename(
                verdicts_path or "").startswith("early_") else "")
            _result_path = os.path.join(
                run_dir,
                "%sengine_selfcheck_result_%s.json"
                % (_prefix, date))
            _result_after = None
            try:
                with open(_result_path, "rb") as _handle:
                    _result_after = _handle.read()
            except OSError:
                _result_after = None
            if _result_after is None:
                print("engine_selfcheck: producer stamp skipped; "
                      "this invocation wrote no result file")
            elif _result_after == _result_before:
                print("engine_selfcheck: producer stamp refused; "
                      "result file is unchanged from before this "
                      "invocation, so it is a stale result")
                _generation_producers.quarantine_stale_record(
                    _result_path)
                rc = 2
            else:
                _record = json.loads(
                    _result_after.decode("utf-8"))
                _slips_path = _arg_value(argv, "--slips") or \
                    os.path.join(run_dir, "slips.json")
                _verdicts_doc = {}
                _slips_doc = {}
                try:
                    with open(verdicts_path or os.path.join(
                            run_dir, "verdicts.json"),
                            encoding="utf-8") as _handle:
                        _verdicts_doc = json.load(_handle)
                    with open(_slips_path,
                              encoding="utf-8") as _handle:
                        _slips_doc = json.load(_handle)
                except Exception:
                    _verdicts_doc, _slips_doc = {}, {}
                _rows = _verdicts_doc.get("verdicts") \
                    if isinstance(_verdicts_doc, dict) \
                    else _verdicts_doc
                _record = _generation_producers.\
                    normalise_self_check_record(
                        _record, _slips_doc, _rows or [])
                _generation_producers.atomic_write_json(
                    _result_path, _record)
                _stamp = _generation_producers.record_gate_file(
                    "self_check", _result_path, run_dir,
                    variant=("early" if _prefix else "main"))
                if _stamp.get("status") == "refused":
                    print("engine_selfcheck: producer stamp "
                          "refused: %s" % _stamp.get("reason"))
                    if _record.get("generation_id"):
                        rc = 2
        except Exception as _stamp_exc:
            print("engine_selfcheck: producer stamp failed: %s"
                  % _stamp_exc)
            rc = 2
    if rc == 0:
        rc = _ledger_gate(run_dir)
    if not promote:
        return rc
    if rc != 0:
        print("engine_selfcheck: --promote refused: engine self-check "
              "did not pass (exit %s) \u2014 verdicts.json / slips.json "
              "untouched" % rc)
        return rc
    try:
        promote_and_gate(
            run_dir, date,
            prefix=("early_" if os.path.basename(verdicts_path or "")
                    .startswith("early_") else ""))
    except Exception as exc:
        print("engine_selfcheck: --promote FAILED: %s" % exc)
        return 2
    return 0

if __name__ == "__main__":
    sys.exit(main())
