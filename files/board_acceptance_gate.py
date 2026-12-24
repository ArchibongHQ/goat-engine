"""Final-artefact acceptance gate for a board that claims to be proper.

The older acceptance runner proves the suite, validator, mutants and
checklist can run. It treats booking, codes, report and delivery as
optional or advisory, so the failures of 23 and 24 Dec 2026 could pass
around it: a report built before booking, a trimmed Lottery code,
unknown booking categories, a below-half named slip, three-odds legs
removed by booking backfill, and no exact-head suite binding.

This gate judges only final artefacts. It never changes a pick, pads a
slip, weakens a floor or invents missing evidence. A missing required
artefact is a failure at the stage that claims it exists.
"""
import argparse
import json
import math
import os
import re
import sys
from collections import Counter

import empty_majority_gate

TARGET_ODDS = dict(empty_majority_gate.TARGET_ODDS)
TARGET_ODDS["three_odds_enhanced"] = 3.0
SUPPORT_LABELS = (
    "audit_not_supported", "audit_weakly_supported",
    "weakly_supported", "unverifiable", "audit_unverifiable",
)


def _rows(doc, key):
    value = (doc or {}).get(key) or []
    if isinstance(value, dict):
        return [dict(v or {}, category=k) for k, v in value.items()]
    return [v for v in value if isinstance(v, dict)]


def _booking_entries(doc):
    slips = (doc or {}).get("slips") or {}
    if isinstance(slips, dict):
        return [(str(k), v) for k, v in slips.items()
                if isinstance(v, dict)]
    return [(str(v.get("name") or i), v)
            for i, v in enumerate(slips) if isinstance(v, dict)]


def _category(name, entry):
    category = str((entry or {}).get("category") or "").strip()
    if not category:
        category = re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")
    category = re.sub(r"_part\d+$", "", category)
    indexed = re.sub(r"_\d+$", "", category)
    if indexed in empty_majority_gate.ACTIVE_CATEGORIES:
        return indexed
    return category


def _leg_identity(leg):
    return (
        str(leg.get("eventId") or leg.get("event_id") or ""),
        str(leg.get("bound_market") or leg.get("market") or ""),
        leg.get("bound_specifier", leg.get("specifier")),
        str(leg.get("bound_outcome") or leg.get("outcome") or ""),
    )


def _banned_leg(leg):
    _event, market, _specifier, outcome = _leg_identity(leg)
    market_l = market.lower()
    outcome_l = outcome.lower().strip()
    if outcome_l.startswith("under"):
        return "Under outcome"
    if "under" in market_l and outcome_l not in ("over",) \
            and not outcome_l.startswith("over "):
        return "Under-direction market shape"
    if outcome_l == "no" and (
            "both teams to score" in market_l or market_l == "gg"
            or "score in both halves" in market_l
            or "win either half" in market_l or "under" in market_l):
        return "banned No shape"
    return None


def _support_counts(slips_doc):
    counts = Counter()
    total = 0
    for slip in _rows(slips_doc, "slips"):
        for leg in slip.get("legs") or []:
            if not isinstance(leg, dict):
                continue
            total += 1
            labels = []
            for key in ("gate_labels", "labels", "speculative_labels"):
                value = leg.get(key) or []
                labels.extend(value if isinstance(value, list) else [value])
            for key in ("evidence_verdict",
                        "evidence_audit_accepted_verdict"):
                if leg.get(key):
                    labels.append(leg[key])
            text = " ".join(str(x).lower() for x in labels)
            for label in SUPPORT_LABELS:
                if label in text:
                    counts[label] += 1
    return total, dict(counts)


def assess_final_board(*, verdicts=None, slips=None, booking=None,
                       codes=None, report_html="", checklist=None,
                       release_gate=None, arbiter=None, suite=None,
                       enrichment=None, delivery=None, scoring=None,
                       stage="pre_delivery", file_times=None,
                       expected_head=None):
    """Return passed, failures, warnings, metrics and stage matrix.

    stage is pre_delivery, delivered or scored. Later stages require
    every earlier proof plus their own receipts or settlement record.
    """
    failures, warnings = [], []
    matrix = {}

    def fail(stage_name, message):
        failures.append("%s: %s" % (stage_name, message))
        matrix[stage_name] = "FAIL"

    def ok(stage_name):
        matrix.setdefault(stage_name, "PASS")

    required = {
        "acquisition": verdicts, "arbiter": arbiter, "slips": slips,
        "validator_checklist": checklist, "release": release_gate,
        "booking_reload": booking, "codes": codes,
        "report": report_html, "suite": suite,
    }
    for name, value in required.items():
        if value in (None, "", {}, []):
            fail(name, "required final artefact is missing")
        else:
            ok(name)
    if failures and verdicts is None:
        return {"passed": False, "failures": failures,
                "warnings": warnings, "metrics": {}, "matrix": matrix}

    verdict_rows = _rows(verdicts, "verdicts")
    universe = [str(x) for x in
                (verdicts or {}).get("fixture_universe_event_ids") or []]
    verdict_ids = [str(r.get("eventId") or r.get("event_id") or "")
                   for r in verdict_rows]
    selections = [r for r in verdict_rows
                  if str(r.get("verdict") or "").upper() == "SELECTION"]
    no_bets = [r for r in verdict_rows
               if str(r.get("verdict") or "").upper() != "SELECTION"]
    if len(verdict_ids) != len(set(verdict_ids)) or "" in verdict_ids:
        fail("acquisition", "verdict fixture identities are missing or duplicated")
    if universe and set(universe) != set(verdict_ids):
        fail("acquisition",
             "fixture universe count %d does not reconcile with %d verdicts"
             % (len(universe), len(verdict_rows)))
    if len(selections) + len(no_bets) != len(verdict_rows):
        fail("acquisition", "selection and No bet counts do not reconcile")

    summary = (arbiter or {}).get("summary") or {}
    final_picks = _rows(arbiter, "final_picks")
    chosen = summary.get("chosen")
    if chosen is not None and chosen != len(final_picks):
        fail("arbiter", "chosen count %r does not equal %d final picks"
             % (chosen, len(final_picks)))
    engine_sum = (summary.get("chosen_goat") or 0) + \
        (summary.get("chosen_oracle") or 0)
    if chosen is not None and engine_sum != chosen:
        fail("arbiter", "GOAT plus Oracle choices do not equal chosen count")
    if summary.get("reject_both"):
        fail("arbiter", "Arbiter rejected both engines on %s fixture(s)"
             % summary["reject_both"])
    if (arbiter or {}).get("withheld") or \
            (arbiter or {}).get("booking_allowed") is not True:
        fail("arbiter", "Arbiter record is withheld or booking is not allowed")
    if not (verdicts or {}).get("arbiter_promoted"):
        fail("arbiter", "canonical verdicts do not carry Arbiter promotion")
    final_by_event = {}
    for pick in final_picks:
        event = str(pick.get("event_id") or pick.get("eventId") or "")
        if event in final_by_event:
            fail("arbiter", "duplicate Arbiter final for %s" % event)
        final_by_event[event] = pick
        banned = _banned_leg(pick)
        if banned:
            fail("arbiter", "banned final leg (%s) for %s" % (banned, event))
    for row in selections:
        event = str(row.get("eventId") or row.get("event_id") or "")
        pick = final_by_event.get(event)
        if pick and (str(pick.get("market") or "") != str(row.get("market") or "")
                     or str(pick.get("outcome") or "")
                     != str(row.get("outcome") or "")):
            fail("verifier",
                 "shipped selection differs from locked Arbiter final for %s"
                 % event)
    verifier = (checklist or {}).get("verifier_result")
    if verifier and "PASS" not in str(verifier):
        fail("verifier", "verifier result is %r, not a labelled pass" % verifier)
    if summary.get("deterministic_fallbacks"):
        disclosure = str(report_html or "").lower()
        if "deterministic fallback" not in disclosure \
                and "judge unavailable" not in disclosure:
            fail("arbiter",
                 "deterministic fallback ran but the report does not disclose it")
        else:
            warnings.append(
                "Arbiter used deterministic fallback on %s fixture(s); "
                "model fact-check proof is not claimed"
                % summary["deterministic_fallbacks"])

    slip_rows = _rows(slips, "slips")
    slip_categories = [_category(r.get("name"), r) for r in slip_rows]
    if len(slip_rows) != len(empty_majority_gate.ACTIVE_CATEGORIES) \
            or set(slip_categories) != set(empty_majority_gate.ACTIVE_CATEGORIES):
        fail("slips",
             "slip categories are not exactly the active twenty-one: %s"
             % sorted(slip_categories))
    if len(slip_categories) != len(set(slip_categories)):
        fail("slips", "duplicate slip category rows are present")
    for slip in slip_rows:
        for leg in slip.get("legs") or []:
            if isinstance(leg, dict) and _banned_leg(leg):
                fail("slips", "banned leg in %s: %s %s"
                     % (_category(slip.get("name"), slip),
                        _leg_identity(leg)[1], _leg_identity(leg)[3]))
        if not slip.get("legs") and not (
                slip.get("empty_reason") or slip.get("note")):
            fail("slips", "empty %s slip has no plain reason"
                 % _category(slip.get("name"), slip))

    if (checklist or {}).get("validator_exit") != 0:
        fail("validator_checklist", "validator exit is not zero")
    final_gate = (checklist or {}).get("final_gate") or {}
    if final_gate.get("blocked"):
        fail("validator_checklist", "final checklist gate is blocked")
    for item in (checklist or {}).get("items") or []:
        if not isinstance(item, dict) or item.get("status") != "FAIL":
            continue
        if item.get("blocking") is True or item.get("id") not in (
                final_gate.get("nonblocking_fails") or []):
            fail("validator_checklist",
                 "blocking checklist failure %s remains" % item.get("id"))
    if (release_gate or {}).get("passed") is not True \
            or (release_gate or {}).get("withheld"):
        fail("release", "release gate did not pass cleanly")

    if (suite or {}).get("status") != "PASS" \
            or (suite or {}).get("exit_code") != 0:
        fail("suite", "recorded suite is not a clean pass")
    suite_head = (suite or {}).get("head") or (suite or {}).get("git_head") \
        or (suite or {}).get("commit")
    if not suite_head:
        fail("suite", "suite record is not bound to an exact code head")
    elif expected_head and suite_head != expected_head:
        fail("suite", "suite head %s does not equal executing head %s"
             % (suite_head, expected_head))

    entries = _booking_entries(booking)
    coded_categories = set()
    code_owners = {}
    unique_booked = set()
    for name, entry in entries:
        category = _category(name, entry)
        if category in empty_majority_gate.RETIRED_CATEGORIES:
            fail("booking_reload", "retired category %s was booked" % category)
        elif category not in empty_majority_gate.ACTIVE_CATEGORIES:
            fail("booking_reload", "unknown category %s was booked" % category)
        legs = [x for x in entry.get("booked_legs") or []
                if isinstance(x, dict)]
        code = entry.get("code")
        if not code:
            continue
        coded_categories.add(category)
        if code in code_owners and {code_owners[code], category} != {
                "single_pick", "singles_basket"}:
            fail("booking_reload",
                 "duplicate code %s spans %s and %s"
                 % (code, code_owners[code], category))
        code_owners.setdefault(code, category)
        if not legs:
            fail("booking_reload", "%s has a code but no booked legs" % category)
        if entry.get("verified") is not True:
            fail("booking_reload",
                 "%s code is not reload verified" % category)
        detail = " ".join(str(entry.get(k) or "") for k in
                          ("error", "mismatch", "reload_mismatch",
                           "trimmed", "shortfall"))
        if re.search(r"trimmed|mismatch|substitution", detail, re.I):
            fail("booking_reload",
                 "%s reload is trimmed or mismatched: %s" % (category, detail))
        booked_count = entry.get("booked_count", entry.get("booked"))
        if booked_count is not None and booked_count != len(legs):
            fail("booking_reload",
                 "%s booked count %r does not equal %d legs"
                 % (category, booked_count, len(legs)))
        product = 1.0
        for leg in legs:
            event, market, specifier, outcome = _leg_identity(leg)
            if not event or not market or specifier is None or not outcome:
                fail("booking_reload",
                     "%s leg lacks booking identity event/market/specifier/outcome"
                     % category)
            if _banned_leg(leg):
                fail("booking_reload", "banned booked leg in %s" % category)
            unique_booked.add(event)
            odds = leg.get("bound_odds", leg.get("odds"))
            if not isinstance(odds, (int, float)) or odds <= 1:
                fail("booking_reload", "%s leg has no lawful odds" % category)
            else:
                product *= float(odds)
        total = entry.get("totalOdds")
        if not isinstance(total, (int, float)):
            fail("booking_reload", "%s has no numeric total odds" % category)
        else:
            if legs and abs(product - float(total)) > max(0.05, total * 0.02):
                fail("booking_reload",
                     "%s total odds %.2f do not reconcile with leg product %.2f"
                     % (category, total, product))
            target = TARGET_ODDS.get(category)
            if target and float(total) < target * 0.5:
                fail("postbooking",
                     "%s coded at %.2f, below half its %.0f odds target"
                     % (category, total, target))
    coded_core = coded_categories & set(empty_majority_gate.CORE_CATEGORIES)
    if len(coded_core) < 4:
        fail("postbooking",
             "only %d core categories carry verified codes; floor is four"
             % len(coded_core))
    drops = []
    for doc in (booking, codes):
        drops.extend((doc or {}).get("drops") or [])
    for drop in drops:
        if not isinstance(drop, dict):
            continue
        if str(drop.get("slip") or "").lower() in ("3 odds", "three_odds") \
                and drop.get("reason") == "slip_definition":
            fail("booking_reload",
                 "3 odds legs were removed by booking slip-definition gate; "
                 "bridge-leg handling is not proven")
    three = next((r for r in slip_rows
                  if _category(r.get("name"), r) == "three_odds"), {})
    if "three_odds" not in coded_categories:
        if not (three.get("empty_reason") or three.get("note")):
            fail("slips", "empty 3 odds slip has no honest reason")
        if re.search(r"free trial[^<]{0,80}(code|reveal|available)",
                     str(report_html or ""), re.I):
            fail("report", "empty 3 odds slip still claims Free Trial value")

    times = file_times or {}
    if times.get("report") is not None and times.get("booking") is not None \
            and times["report"] < times["booking"]:
        fail("report", "report was built before booking")
    for code in code_owners:
        if code not in str(report_html or ""):
            fail("report", "booked code %s is absent from the report" % code)
    support_total, support = _support_counts(slips)
    report_l = str(report_html or "").lower()
    if support and "support composition" not in report_l:
        fail("report",
             "support labels exist but support composition is not printed")
    if "verifier-supported" in report_l or "verifier supported" in report_l:
        fail("report", "board is described as verifier-supported")

    coverage = (enrichment or {}).get("coverage") or enrichment or {}
    for key, label in (("xg", "expected goals"), ("weather", "weather"),
                       ("football_data", "football-data")):
        value = coverage.get(key)
        if isinstance(value, dict):
            covered, total = value.get("covered"), value.get("total")
        elif isinstance(value, (list, tuple)) and len(value) == 2:
            covered, total = value
        else:
            continue
        if total and covered is not None and covered < total:
            if label not in report_l and "not publicly available" not in report_l \
                    and "goals-only" not in report_l:
                fail("data", "%s coverage %s/%s is not disclosed"
                     % (label, covered, total))
            if key == "xg" and covered == 0 and "xg_10" in coded_categories:
                fail("data", "xG slip coded with zero expected-goals coverage")

    if stage in ("delivered", "scored"):
        receipts = (delivery or {}).get("receipts") or []
        by_channel = {}
        for receipt in receipts:
            if not isinstance(receipt, dict):
                continue
            key = (receipt.get("channel"), receipt.get("kind"))
            if receipt.get("status") == "sent":
                if key in by_channel and not receipt.get("supersedes"):
                    fail("delivery", "duplicate sent receipt for %s" % (key,))
                by_channel[key] = receipt
        for channel in ("telegram", "whatsapp", "main"):
            if not any(k[0] == channel for k in by_channel):
                fail("delivery", "no sent %s receipt" % channel)
        lucky = [r for r in receipts if isinstance(r, dict)
                 and r.get("kind") == "feeling_lucky"]
        for receipt in lucky:
            if receipt.get("channel") != "whatsapp":
                fail("delivery", "Feeling Lucky receipt is not WhatsApp only")
            code = receipt.get("code")
            if code and code in str(report_html or ""):
                fail("delivery", "Feeling Lucky code appears in the report")
        if by_channel:
            ok("delivery")
    if stage == "scored":
        settled = (scoring or {}).get("settled") or {}
        total = sum(settled.get(k, 0) for k in ("won", "lost", "push"))
        if not scoring or total != scoring.get("headline_legs"):
            fail("scoring", "settled won/lost/push counts do not reconcile")
        else:
            ok("scoring")

    for name in ("acquisition", "arbiter", "verifier", "slips",
                 "validator_checklist", "release", "suite",
                 "booking_reload", "postbooking", "report", "data"):
        ok(name)
    metrics = {
        "fixtures": len(verdict_rows), "selections": len(selections),
        "no_bets": len(no_bets), "arbiter_finals": len(final_picks),
        "slip_categories": len(slip_rows),
        "coded_categories": len(coded_categories),
        "coded_core_categories": len(coded_core),
        "unique_booked_fixtures": len(unique_booked),
        "support_leg_instances": support_total,
        "support_counts": support,
    }
    return {"passed": not failures, "failures": failures,
            "warnings": warnings, "metrics": metrics, "matrix": matrix}


def _load(path):
    if not path or not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def assess_run_dir(run_dir, stage="pre_delivery", expected_head=None,
                   delivery_path=None, scoring_path=None):
    date = os.path.basename(os.path.abspath(run_dir))
    booking_path = os.path.join(run_dir, "booking_%s.json" % date)
    report_path = os.path.join(run_dir, "report.html")
    report = ""
    if os.path.exists(report_path):
        with open(report_path, encoding="utf-8", errors="replace") as fh:
            report = fh.read()
    times = {}
    for key, path in (("report", report_path), ("booking", booking_path)):
        if os.path.exists(path):
            times[key] = os.path.getmtime(path)
    return assess_final_board(
        verdicts=_load(os.path.join(run_dir, "verdicts.json")),
        slips=_load(os.path.join(run_dir, "slips.json")),
        booking=_load(booking_path),
        codes=_load(os.path.join(run_dir, "codes.json")),
        report_html=report,
        checklist=_load(os.path.join(run_dir, "checklist.json")),
        release_gate=_load(os.path.join(run_dir, "release_gate.json")),
        arbiter=_load(os.path.join(run_dir, "arbiter_record.json")),
        suite=_load(os.path.join(run_dir, "suite_result.json")),
        enrichment=_load(os.path.join(run_dir, "enrichment_summary.json")),
        delivery=_load(delivery_path), scoring=_load(scoring_path),
        stage=stage, file_times=times, expected_head=expected_head)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_dir")
    parser.add_argument("--stage", default="pre_delivery",
                        choices=("pre_delivery", "delivered", "scored"))
    parser.add_argument("--expected-head")
    parser.add_argument("--delivery")
    parser.add_argument("--scoring")
    args = parser.parse_args(argv)
    result = assess_run_dir(args.run_dir, stage=args.stage,
                            expected_head=args.expected_head,
                            delivery_path=args.delivery,
                            scoring_path=args.scoring)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
