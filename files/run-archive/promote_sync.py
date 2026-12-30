#!/usr/bin/env python3
"""Sync the Goal Verifier's promoted board (plain verdicts.json / slips.json
in the run folder) back into the early_* files, preserving the early
envelopes. Also copies verifier_result_<date>.json to
early_verifier_result_<date>.json. Run after goal_verifier.py --promote.
Then run merge_early.py rebuild + validate_board.py again before booking.
"""
import json, os, stat, sys, tempfile

RUN = "/home/hatch/workspace/daily-runs/2026-12-05"
DATE = "2026-12-05"


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def atomic_write(path, obj):
    """Write obj as json to path through an exclusive temp plus replace.

    Opening a fixed temp name follows a planted hardlink or symlink
    and truncates the outside file (lane 4458 hole 8). mkstemp makes
    a fresh exclusive inode in the target folder, so a planted link
    at the old temp name is ignored and one at the target name is
    replaced itself, never written through. An existing target keeps
    its permission bits; a new file gets 0o644. Record bytes are
    unchanged: ensure_ascii False, indent 1, no trailing newline.
    """
    data = json.dumps(obj, ensure_ascii=False, indent=1).encode("utf-8")
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".atomic-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        try:
            _st = os.lstat(path)
            mode = (_st.st_mode & 0o777
                    if stat.S_ISREG(_st.st_mode) else 0o644)
        except OSError:
            mode = 0o644
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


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
