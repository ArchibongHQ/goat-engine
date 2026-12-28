#!/usr/bin/env python3
"""Re-cut the 6 Dec 2026 early-pass board after the WITHHELD (F-212).

The staged board (21:38 WAT, 5 Dec) holds 24 selections / 24 legs, combined
odds 33,170.47. One leg kicked off at 00:00 WAT before the re-cut
(sr:match:77363154, CD Plaza Amador Panama City v CD Arabe Unido, Both
Halves Under X.5 No @1.52). It cannot be booked (rule 21: already kicked
off), so:
  - its verdict becomes NO_BET with no_bet_reason_code "kicked_off"
    (mirrors the Palmeiras U20 NO_BET shape in stage_early_board.py;
    the evaluated families are kept — the analysis did happen);
  - its leg is dropped from the Overnight slip;
  - combined_odds is recomputed as the product of the 23 live legs.
The staged originals are preserved as early_verdicts.staged.json and
early_slips.staged.json (never overwritten on a re-run). The re-cut record
goes to early_board_recut.json. Writes are atomic through an exclusive temp
inode in the run folder, moved onto the target with os.replace, so a
name planted at the old fixed temp path is never written through.
Run: python3 recut_early_board.py   (cwd: the 6 Dec run folder)
"""
import json
import math
import os
import shutil
import stat
import tempfile
from datetime import datetime, timezone

RUN = "/home/hatch/workspace/daily-runs/2026-12-06"
DEAD = "sr:match:77363154"


def ts():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def atomic_write(path, obj):
    """Write obj as JSON to path atomically through an exclusive inode.

    Inputs: target path and JSON-serialisable object. Output: none.
    Failure: any write or replace error propagates, the old target is
    kept, and only this call's own temp file is removed.
    """
    folder = os.path.dirname(os.path.abspath(path))
    try:
        mode = stat.S_IMODE(os.lstat(path).st_mode) & 0o777
        if os.path.islink(path):
            mode = 0o644
    except OSError:
        mode = 0o644
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(
            dir=folder, prefix=".recut-early-board-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise


def main():
    v_path = os.path.join(RUN, "early_verdicts.json")
    s_path = os.path.join(RUN, "early_slips.json")
    # --- preserve the staged originals (first run only) ---
    for src, dst in ((v_path, os.path.join(RUN, "early_verdicts.staged.json")),
                     (s_path, os.path.join(RUN, "early_slips.staged.json"))):
        if not os.path.exists(dst):
            shutil.copy2(src, dst)
            print(f"backed up {os.path.basename(src)} -> {os.path.basename(dst)}")
        else:
            print(f"backup already exists: {os.path.basename(dst)} (kept)")

    verdicts_doc = load(v_path)
    slips_doc = load(s_path)
    verdicts = verdicts_doc["verdicts"]
    slip = slips_doc["slips"][0]
    assert slip["name"] == "Overnight", slip["name"]
    assert len(verdicts) == 24 and len(slip["legs"]) == 24

    # --- verdict: SELECTION -> NO_BET / kicked_off ---
    dead_v = None
    for v in verdicts:
        if v["eventId"] == DEAD:
            dead_v = v
            break
    assert dead_v is not None and dead_v["verdict"] == "SELECTION"
    orig = {"market": dead_v["market"], "outcome": dead_v["outcome"],
            "odds": dead_v["odds"], "confidence": dead_v["confidence"],
            "combined_score": dead_v["combined_score"],
            "raw_edge": dead_v["raw_edge"]}
    dead_v["verdict"] = "NO_BET"
    dead_v["no_bet_reason_code"] = "kicked_off"
    dead_v["market"] = None
    dead_v["market_id"] = None
    dead_v["outcome"] = None
    dead_v["specifier"] = ""
    dead_v["odds"] = None
    dead_v["confidence"] = None
    dead_v["implied_prob"] = None
    dead_v["raw_prob"] = None
    dead_v["raw_edge"] = None
    dead_v["value_edge"] = None
    dead_v["edge_basis"] = None
    dead_v["bookAs"] = None
    dead_v["flag_for_oddsportal"] = False
    dead_v["score_breakdown"] = None
    dead_v["combined_score"] = None
    dead_v["rationale"] = (
        "Kicked off at 00:00 WAT before the re-cut (6 Dec ~00:15 WAT) — cannot be "
        "booked (rule 21, kicked_off). The analysis had selected Both Halves Under "
        "1.5 – No @1.52 (combined score 75.63, confidence 71, raw edge +19.5); the "
        "leg is dropped, not re-picked.")
    # evaluated_families, p_win, p_draw, pivoted, thin_data, previews_found
    # are kept: the analysis happened and the record stays honest.

    # --- slip: drop the dead leg, recompute combined odds ---
    legs_before = slip["legs"]
    legs_after = [l for l in legs_before if l["eventId"] != DEAD]
    assert len(legs_after) == 23 and len(legs_before) - len(legs_after) == 1
    slip["legs"] = legs_after
    combined = round(math.prod(l["odds"] for l in legs_after), 2)
    slip["combined_odds"] = combined
    # estimated hit rate: product of leg win probabilities (raw_prob/100),
    # same definition as the stage file.
    hit = math.prod(l["raw_prob"] / 100.0 for l in legs_after)
    slip["estimated_hit_rate"] = round(hit, 6)

    atomic_write(v_path, verdicts_doc)
    atomic_write(s_path, slips_doc)

    recut = {
        "date": "2026-12-06", "run": "early_pass", "action": "recut_after_withheld",
        "recut_at_utc": ts(),
        "dropped": [{"eventId": DEAD,
                     "match": f"{orig and dead_v['home']} v {dead_v['away']}",
                     "league": dead_v["league"],
                     "kickoff_wat": dead_v["kickoff_wat"],
                     "reason": "kicked_off at 00:00 WAT before the re-cut",
                     "original_pick": orig}],
        "selections_before": 24, "selections_after": 23, "no_bets_after": 1,
        "legs_before": 24, "legs_after": 23,
        "combined_odds_before": 33170.47, "combined_odds_after": combined,
        "estimated_hit_rate_after": slip["estimated_hit_rate"],
        "staged_backups": ["early_verdicts.staged.json", "early_slips.staged.json"],
    }
    atomic_write(os.path.join(RUN, "early_board_recut.json"), recut)
    print(f"re-cut done: 24 -> 23 legs, combined odds 33170.47 -> {combined}, "
          f"est hit rate {slip['estimated_hit_rate']}")
    print(f"dropped: {DEAD} {dead_v['home']} v {dead_v['away']} (kicked off 00:00 WAT)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
