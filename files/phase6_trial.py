"""Phase 6 trial: recorded board, bridge advisor, token counts.
Usage: python3 phase6_trial.py <verdicts.json> <bridge_dir> [limit]
Writes requests, applies any responses present, prints JSON summary.
Flag forced ON inside trial only; verdicts file never modified."""
import copy
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["GOAT_PHASE6_LLM_CHECK"] = "1"
from llm_advisor import FileBridgeAdvisor, priced_pool_from_candidates  # noqa
from llm_check import run_llm_checks, select_short_list  # noqa


def main():
    verdicts_path, bridge = sys.argv[1], sys.argv[2]
    limit = int(sys.argv[3]) if len(sys.argv) > 3 else 20
    data = json.load(open(verdicts_path))
    verdicts = copy.deepcopy(data["verdicts"] if isinstance(data, dict)
                             else data)
    short = select_short_list(verdicts)[:limit]
    keep_ids = {id(v) for v in short}
    trial = [v for v in verdicts if id(v) in keep_ids]
    pool = {}
    cand_dir = os.path.join(os.path.dirname(verdicts_path),
                            "analysis_results")
    batches = {}
    for n in range(1, 7):
        p = os.path.join(cand_dir, "batch_%d_candidates.json" % n)
        if os.path.exists(p):
            batches[n] = json.load(open(p))
    pool = priced_pool_from_candidates(batches)
    advisor = FileBridgeAdvisor(bridge)
    summary = run_llm_checks(trial, advisor=advisor,
                             candidates_by_event=pool)
    records = [{"eventId": v.get("eventId"),
                "fixture": "%s v %s" % (v.get("home"), v.get("away")),
                "pick": "%s %s @%s" % (v.get("market"), v.get("outcome"),
                                       v.get("odds")),
                "llm_check": v.get("llm_check")} for v in trial]
    print(json.dumps({"summary": summary, "usage": advisor.usage,
                      "priced_pool_fixtures": len(pool),
                      "records": records}, indent=1, default=str))


if __name__ == "__main__":
    main()
