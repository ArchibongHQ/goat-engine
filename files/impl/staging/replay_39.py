#!/usr/bin/env python3
"""Replay driver: run the 39Billion adjudication layer over today's 39
fixtures from frozen inputs and score verdict + market vs ground truth.

Inputs (all frozen, no live I/O):
  - local_data.json   (SportyBet odds as verified + packet stats)
  - web_inputs.json   (transcribed web cross-check record, v1)
  - adjudication.json (ground truth verdicts, read-only)
  - ground_truth_markets.json (ground-truth market identity per fixture)

Pass bar: 39/39 analysis (verdict AND market on every fixture); binding
37/37 excluding #25/#37 (kicked off during booking — methodology s7.5).
Exit code non-zero unless the binding bar passes.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC39 = Path("/home/hatch/workspace/scratch/39billion-2026-12-05")
sys.path.insert(0, str(HERE / "staging"))

from adjudicate_39b import adjudicate, parse_pick  # noqa: E402

NON_BINDING = {25, 37}  # kicked off 15:00 WAT during booking; KEEP stands


def main():
    local = json.loads((SRC39 / "local_data.json").read_text())
    adj = json.loads((SRC39 / "adjudication.json").read_text())
    web = json.loads((HERE / "web_inputs.json").read_text())
    gt_markets = json.loads((HERE / "ground_truth_markets.json").read_text())

    results = []
    for rec in sorted(local, key=lambda r: r["n"]):
        n = rec["n"]
        pick_rec = {
            "n": n,
            "eventId": rec["eventId"],
            "home": rec["home"],
            "away": rec["away"],
            "pick_39b": rec["pick_39b"],
            "quoted_odds": rec["quoted_odds"],
            "sportybet_odds": (rec.get("sportybet_exact") or {}).get("odds"),
            "ref_odds": rec.get("ref_odds") or {},
        }
        out = adjudicate(pick_rec, web[str(n)])
        gt_verdict = adj["verdicts"][str(n)]
        gt_market = gt_markets[str(n)]
        # Rule 7 assertion: a substitute must keep the fixture.
        assert out["eventId"] == rec["eventId"]
        verdict_ok = out["verdict"] == gt_verdict
        market_ok = list(out["market"]) == list(gt_market)
        # Derived-verdict cross-check (scope s2.3): verdict must follow the
        # market comparison as well.
        derived = "KEEP" if list(out["market"]) == list(
            parse_pick(rec["pick_39b"], rec["home"], rec["away"])["identity"]) \
            else "MODIFY"
        results.append({
            "n": n,
            "fixture": "%s v %s" % (rec["home"], rec["away"]),
            "pick": rec["pick_39b"],
            "quoted_odds": rec["quoted_odds"],
            "sportybet_odds": pick_rec["sportybet_odds"],
            "price_status": out["price_status"],
            "engine_verdict": out["verdict"],
            "engine_market": out["market"],
            "engine_odds": out.get("odds"),
            "engine_rule": out["rule"],
            "ground_truth_verdict": gt_verdict,
            "ground_truth_market": gt_market,
            "verdict_match": verdict_ok,
            "market_match": market_ok,
            "derived_verdict": derived,
            "derived_agrees": derived == out["verdict"],
            "pass": verdict_ok and market_ok,
            "binding": n not in NON_BINDING,
            "rule_trace": out["rule_trace"],
            "reason": out["reason"],
            "missing": out["missing"],
            "conflicts": out["conflicts"],
        })

    npass = sum(r["pass"] for r in results)
    binding = [r for r in results if r["binding"]]
    npass_b = sum(r["pass"] for r in binding)
    misses = [r for r in results if not r["pass"]]
    summary = {
        "analysis_score": "%d/39" % npass,
        "binding_score": "%d/37" % npass_b,
        "pass": npass == 39,
        "binding_pass": npass_b == 37,
        "misses": [{"n": r["n"], "fixture": r["fixture"],
                    "expected_verdict": r["ground_truth_verdict"],
                    "got_verdict": r["engine_verdict"],
                    "expected_market": r["ground_truth_market"],
                    "got_market": r["engine_market"],
                    "engine_rule": r["engine_rule"],
                    "reason": r["reason"]} for r in misses],
        "results": results,
    }
    (HERE / "replay_39_result.json").write_text(json.dumps(summary, indent=1))
    print("analysis: %s   binding: %s" % (summary["analysis_score"],
                                          summary["binding_score"]))
    for r in misses:
        print("MISS #%d %s: expected %s %s, got %s %s (rule %s)"
              % (r["n"], r["fixture"], r["ground_truth_verdict"],
                 r["ground_truth_market"], r["engine_verdict"],
                 r["engine_market"], r["engine_rule"]))
    if not misses:
        print("ALL 39 MATCH")
    return 0 if npass_b == 37 else 1


if __name__ == "__main__":
    sys.exit(main())
