"""Held evaluator: judge summary against decided flags.

The producer derives model_fact_check_note_summary from the
sanitised flags in exactly one order: decided, then ran, then
degraded, else no model fact check ran. The coherence reader
in arbiter_core judges the summary for closed shape only, so a
lawful summary contradicting those flags still reads coherent.
No consumer reads the summary meaning today. This held report
names the contradiction per record so a later slot can decide
the hardening with evidence.

The summary is descriptive stamp shape only. It is never proof
a model ran, and this report grants nothing: no judge
authority, merge, board, booking, delivery, halt lift, or
issue closure. Judge authority remains Peter rule decision.
"""
import json
import sys

LAWFUL_SUMMARIES = (
    "model_fact_check_ran_and_decided",
    "model_fact_check_ran_but_did_not_decide",
    "no_model_fact_check_decided_degraded_fallback",
    "no_model_fact_check_ran",
)

_FLAG_FIELDS = ("judge_model_decided", "model_fact_check_ran",
                "judge_degraded")

ROWS_BOUND = 100


def _expected_summary(record):
    """Producer derivation, or None when a flag is malformed."""
    flags = {}
    for field in _FLAG_FIELDS:
        value = record.get(field)
        if value is not None and type(value) is not bool:
            return None
        flags[field] = value is True
    if flags["judge_model_decided"]:
        return "model_fact_check_ran_and_decided"
    if flags["model_fact_check_ran"]:
        return "model_fact_check_ran_but_did_not_decide"
    if flags["judge_degraded"]:
        return "no_model_fact_check_decided_degraded_fallback"
    return "no_model_fact_check_ran"


def evaluate(records):
    """Name summary contradictions. Grants are always false."""
    rows = []
    counts = {"contradiction": 0, "agreeing": 0,
              "missing_summary": 0, "invalid_summary": 0,
              "malformed": 0}
    records = records if isinstance(records, list) else []
    for index, record in enumerate(records):
        row = {"index": index, "summary": None,
               "summary_state": "malformed",
               "expected_summary": None,
               "contradiction": False}
        if not isinstance(record, dict):
            counts["malformed"] += 1
            if len(rows) < ROWS_BOUND:
                rows.append(row)
            continue
        expected = _expected_summary(record)
        row["expected_summary"] = expected
        summary = record.get("model_fact_check_note_summary")
        if summary is None:
            row["summary_state"] = "missing"
            counts["missing_summary"] += 1
        elif type(summary) is str and summary in LAWFUL_SUMMARIES:
            row["summary"] = summary
            row["summary_state"] = "lawful"
            if expected is None:
                counts["malformed"] += 1
                row["summary_state"] = "malformed_flags"
            elif summary != expected:
                row["contradiction"] = True
                counts["contradiction"] += 1
            else:
                counts["agreeing"] += 1
        else:
            # Never echo an unlawful value: it could carry a
            # model name or free text into a held report.
            row["summary_state"] = "invalid"
            counts["invalid_summary"] += 1
        if len(rows) < ROWS_BOUND:
            rows.append(row)
    return {
        "held": True,
        "total": len(records),
        "rows_echoed": len(rows),
        "rows_omitted": len(records) - len(rows),
        "rows_bound": ROWS_BOUND,
        "contradiction_count": counts["contradiction"],
        "agreeing_count": counts["agreeing"],
        "missing_summary_count": counts["missing_summary"],
        "invalid_summary_count": counts["invalid_summary"],
        "malformed_count": counts["malformed"],
        "rows": rows,
        "proof_note": (
            "Summary is descriptive stamp shape only, "
            "never proof a model ran."),
        "grants": {
            "judge_authority": False,
            "merge": False,
            "board": False,
            "booking": False,
            "delivery": False,
            "halt_lift": False,
            "closes_issue": False,
        },
    }


def main(argv):
    if len(argv) != 2:
        print("usage: judge_summary_contradiction_held.py "
              "records.json", file=sys.stderr)
        return 2
    try:
        with open(argv[1], encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError):
        print("invalid input", file=sys.stderr)
        return 2
    records = (payload.get("records")
               if isinstance(payload, dict) else payload)
    if not isinstance(records, list):
        print("invalid input", file=sys.stderr)
        return 2
    print(json.dumps(evaluate(records), indent=2,
                     sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
