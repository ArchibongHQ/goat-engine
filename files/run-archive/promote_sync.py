#!/usr/bin/env python3
"""Sync the Goal Verifier's promoted board (plain verdicts.json / slips.json
in the run folder) back into the early_* files, preserving the early
envelopes. Also copies verifier_result_<date>.json to
early_verifier_result_<date>.json. Run after goal_verifier.py --promote.
Then run merge_early.py rebuild + validate_board.py again before booking.
"""
import json, os, sys

RUN = "/home/hatch/workspace/daily-runs/2026-12-05"
DATE = "2026-12-05"


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def atomic_write(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def main():
    promoted_v = load(os.path.join(RUN, "verdicts.json"))
    promoted_s = load(os.path.join(RUN, "slips.json"))
    early_v = load(os.path.join(RUN, "early_verdicts.json"))
    early_s = load(os.path.join(RUN, "early_slips.json"))

    new_v = {k: val for k, val in early_v.items() if k != "verdicts"}
    new_v["verdicts"] = promoted_v["verdicts"]
    atomic_write(os.path.join(RUN, "early_verdicts.json"), new_v)

    new_s = {k: val for k, val in early_s.items() if k != "slips"}
    new_s["slips"] = promoted_s["slips"]
    atomic_write(os.path.join(RUN, "early_slips.json"), new_s)

    res = load(os.path.join(RUN, f"verifier_result_{DATE}.json"))
    atomic_write(os.path.join(RUN, f"early_verifier_result_{DATE}.json"), res)

    n_sel = sum(1 for x in new_v["verdicts"] if x.get("verdict") == "SELECTION")
    print(f"synced: {len(new_v['verdicts'])} verdicts ({n_sel} selections); "
          f"slips: {[s.get('name') for s in new_s['slips']]}")
    for x in new_v["verdicts"]:
        gv = (x.get("goal_verifier") or {})
        print(f"  {x['eventId']} {x.get('verdict')} action={gv.get('action')} "
              f"audit={(gv.get('evidence_audit') or {}).get('verdict')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
