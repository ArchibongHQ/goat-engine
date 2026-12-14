"""B3 daily checker for schema b3_shadow/2 (14 Dec 2026).

Two phases, same file:
  daily   (after the day's last verifier run): header + every row
          schema /2, no duplicate keys, every counted
          (would_have_swapped) row pair-complete — target and shipped
          legs complete, both settlement halves present in shape.
          /1 anywhere = FAIL, never counted.
  settled (48h later): every counted row status=settled with BOTH
          halves result in {win,loss,refund}; closing coverage
          reported per half (CLV bar is >=80% over the sample, so a
          missing closing price is a listed coverage miss, not a
          per-day fail); unsettled rows listed by event_id.

Verdicts: PASS / PASS_SETTLED / NO_FILE / FAIL / NOT_SETTLED.
A closing_implied_prob above the raw 100/closing_odds is flagged
suspect (de-vigged must sit at/below raw unless the closing book was
underround) — flagged, not failed, so a human sees it.
"""
import json
import os
import sys

SCHEMA = "b3_shadow/2"
RESULTS = ("win", "loss", "refund")
LEG_FIELDS = ("market", "outcome", "odds", "market_id", "family", "chat")


def _leg_complete(leg):
    if not isinstance(leg, dict):
        return False
    for field in LEG_FIELDS:
        value = leg.get(field)
        if value is None or value == "":
            return False
    try:
        return float(leg["odds"]) > 1.0
    except (TypeError, ValueError):
        return False


def _half_shape_ok(half):
    return isinstance(half, dict) and \
        set(half) == {"result", "closing_odds", "closing_implied_prob"}


def check_rows(header, rows, phase="daily"):
    problems, suspects = [], []
    if not isinstance(header, dict) or header.get("kind") != "b3_shadow":
        problems.append("bad header kind")
    if (header or {}).get("schema") != SCHEMA:
        problems.append("header schema %r != %s (/1 never counts)"
                        % ((header or {}).get("schema"), SCHEMA))
    if (header or {}).get("rows") != len(rows):
        problems.append("header row count mismatch")

    keys = []
    for row in rows:
        if row.get("schema") != SCHEMA:
            problems.append("row schema %r != %s event_id=%s"
                            % (row.get("schema"), SCHEMA,
                               row.get("event_id")))
        target = row.get("target") or {}
        keys.append((row.get("event_id"), target.get("market_id"),
                     str(target.get("specifier") or ""),
                     target.get("outcome")))
    dupes = len(keys) - len(set(keys))
    if dupes:
        problems.append("duplicate keys: %d" % dupes)

    counted = [r for r in rows if r.get("would_have_swapped")]
    unsettled, closing_missing = [], []
    closing_present = closing_total = 0
    for row in counted:
        eid = row.get("event_id")
        if not eid:
            problems.append("counted row without event_id")
        if not _leg_complete(row.get("target")):
            problems.append("blocked leg incomplete event_id=%s" % eid)
        if not _leg_complete(row.get("shipped")):
            problems.append("shipped leg incomplete event_id=%s" % eid)
        if row.get("rule25_ev_pts") is None or \
                row.get("chat_gain_pts") is None:
            problems.append("EV/gain missing event_id=%s" % eid)
        for leg_name in ("target", "shipped"):
            leg = row.get(leg_name) or {}
            implied = leg.get("implied_prob")
            if implied is None or not (0 < float(implied) < 100):
                # Taken de-vigged prob is the CLV input; missing is a
                # coverage suspect, not a day-blocking fail.
                suspects.append("taken implied_prob missing/invalid "
                                "%s %s" % (eid, leg_name))
        settlement = row.get("settlement") or {}
        if "result" in settlement or "closing_odds" in settlement:
            problems.append("legacy single settlement fields event_id=%s"
                            % eid)
        for name in ("blocked", "shipped"):
            half = settlement.get(name)
            if not _half_shape_ok(half):
                problems.append("settlement.%s shape bad event_id=%s"
                                % (name, eid))
                continue
            closing_total += 1
            odds, implied = half["closing_odds"], \
                half["closing_implied_prob"]
            if odds is not None and implied is not None:
                closing_present += 1
                if not (0 < float(implied) < 100):
                    problems.append(
                        "closing_implied_prob out of (0,100) %s %s"
                        % (eid, name))
                elif float(implied) > 100.0 / float(odds) + 0.01:
                    suspects.append(
                        "closing_implied_prob above raw 100/odds "
                        "(vigged?) %s %s" % (eid, name))
            elif phase == "settled":
                closing_missing.append("%s:%s" % (eid, name))
        if phase == "settled":
            halves_ok = all(
                _half_shape_ok(settlement.get(n)) and
                settlement[n]["result"] in RESULTS
                for n in ("blocked", "shipped"))
            if settlement.get("status") != "settled" or not halves_ok:
                unsettled.append(eid)

    fam = {f: sum(1 for r in counted if r.get("family") == f)
           for f in ("draw_no_bet", "double_chance")}
    summary = {
        "rows": len(rows), "counted": len(counted),
        "dnb": fam["draw_no_bet"], "dc": fam["double_chance"],
        "dupes": dupes, "problems": problems, "suspects": suspects,
        "unsettled": unsettled, "closing_missing": closing_missing,
        "closing_coverage": (closing_present, closing_total),
    }
    if problems:
        summary["verdict"] = "FAIL"
    elif phase == "settled" and unsettled:
        summary["verdict"] = "NOT_SETTLED"
    elif phase == "settled":
        summary["verdict"] = "PASS_SETTLED"
    else:
        summary["verdict"] = "PASS"
    return summary


def check_file(path, phase="daily"):
    if not os.path.exists(path):
        return {"verdict": "NO_FILE",
                "note": "prove a post-merge verifier run happened and "
                        "blocked zero, or the day does not count"}
    with open(path) as fh:
        lines = [json.loads(l) for l in fh if l.strip()]
    if not lines:
        return {"verdict": "FAIL", "problems": ["empty file"]}
    return check_rows(lines[0], lines[1:], phase)


if __name__ == "__main__":
    phase = sys.argv[2] if len(sys.argv) > 2 else "daily"
    result = check_file(sys.argv[1], phase)
    print(json.dumps(result, indent=2, default=str))
    print("VERDICT", result["verdict"])
