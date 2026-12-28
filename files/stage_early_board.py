#!/usr/bin/env python3
"""Stage the 5 Dec 2026 early-pass board from the single-file driver output.

Reads early_analysis.json (build_early_analysis.py verdicts), asserts the
merge contract (SELECTION, 22 canonical family keys in order, numeric
combined_score on every family, specifier present), sorts by kickoff, appends
the Palmeiras U20 NO_BET (data_void — props-only markets, no priceable
market under the 16-family driver), and builds the pre-verifier Overnight
slip (ALL selections, ranked by combined score) via merge_early's leg /
slip_doc so the slip math is identical. Writes early_verdicts.json +
early_slips.json + early_board_stage.json (dropped phantoms + no-bet record).
Phantom 11111111 fixtures are NEVER staged (validator structural FAIL, NE6).
Run: python3 stage_early_board.py
"""
import json, os, stat, sys, tempfile
from datetime import datetime, timezone

RUN = "/home/hatch/workspace/daily-runs/2026-12-06"
DATE = "2026-12-06"
sys.path.insert(0, RUN)
import merge_early as ME

FAMILIES = ME.FAMILIES
PHANTOM_PREFIX = "sr:match:11111111"
PALMEIRAS = "sr:match:77260348"


def ts():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def atomic_write(path, obj):
    """Write JSON through an exclusive temp inode, then replace.

    A fixed temp name could be planted as a hardlink or symlink and
    written through, so the temp file is created exclusively in the
    target folder, flushed and fsynced, given the existing file mode
    with special bits masked (0o644 for a new file or a symlink
    target), then moved over the target with os.replace. The byte
    format is unchanged. A failure removes only this temp, keeps the
    old target, and re-raises under the existing contract.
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
            dir=folder, prefix=".stage-early-", suffix=".tmp")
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


def no_bet_families():
    """22 canonical keys, 0.0 scores, honest not-offered reasons (mirrors the
    main run's NO_BET shape: bookAs null, pick fields null)."""
    reasons = {
        "1x2": "No 1X2 market offered on this fixture.",
        "double_chance": "No Double Chance market offered on this fixture.",
        "draw_no_bet": "No Draw No Bet market offered on this fixture.",
        "asian_handicap": "No Asian Handicap market offered on this fixture.",
        "handicap_3way": "No 3-way handicap lines offered on this fixture.",
        "totals": "No Over/Under market offered on this fixture.",
        "asian_totals": "No whole-number totals lines offered on this fixture.",
        "team_totals": "No full-time team-total O/U market offered on this fixture.",
        "btts": "No BTTS market offered on this fixture.",
        "both_halves": "No Both Halves Under X.5 market offered on this fixture.",
        "halves": "No halves totals or Win Either Half market offered on this fixture.",
        "result_and_totals": "No Result & Total Goals combos offered on this fixture.",
        "goal_bounds": "No Goal Bounds market offered on this fixture.",
        "to_qualify": "No To Qualify market offered on this fixture.",
        "corners": "No corner markets offered on this fixture.",
        "second_half_goals": "No second-half goals market offered on this fixture.",
        "excluded_number_of_goals": "No Excluded Number of Goals market offered on this fixture.",
        "anytime_goalscorer": "No Anytime Goalscorer market offered on this fixture.",
        "shots_on_target": "No Shots on Target market offered on this fixture.",
        "draw_or_btts": "No Draw or BTTS market offered on this fixture.",
        "clean_sheet": "No Clean Sheet / Win to Nil market offered on this fixture.",  # D-27 (10 Dec 2026)
        "cards_shots_fouls_offsides": "No shots/fouls/offsides/cards markets offered on this fixture.",
    }
    return {k: {"best_line": None, "combined_score": 0.0,
                "reason": reasons[k], "selected": None} for k in FAMILIES}


def main():
    analysis = load(os.path.join(RUN, "early_analysis.json"))
    verdicts = analysis["verdicts"] if isinstance(analysis, dict) else analysis
    events = load(os.path.join(RUN, "early_events.json"))
    ev_list = events["events"] if isinstance(events, dict) else events
    ev_by_id = {e["eventId"]: e for e in ev_list}

    # --- merge contract assertions (same as merge_early merge mode) ---
    for v in verdicts:
        assert v.get("verdict") == "SELECTION", v["eventId"]
        assert list((v.get("evaluated_families") or {}).keys()) == FAMILIES, \
            f"{v['eventId']}: family keys {list((v.get('evaluated_families') or {}).keys())}"
        for k in FAMILIES:
            assert (v["evaluated_families"][k].get("combined_score") is not None), \
                f"{v['eventId']}: family {k} has no combined_score"
        assert v.get("specifier") is not None, v["eventId"]
        assert v.get("bookAs", {}).get("specifier") is not None, v["eventId"]
        assert not str(v["eventId"]).startswith(PHANTOM_PREFIX), \
            f"phantom {v['eventId']} staged — must be dropped, not analysed"
    ids = [v["eventId"] for v in verdicts]
    assert len(ids) == len(set(ids)), "duplicate eventIds"
    verdicts.sort(key=lambda v: v["kickoff_wat"])

    # --- Palmeiras U20 NO_BET (data_void) — 5 Dec only; append only if present ---
    if PALMEIRAS not in ev_by_id:
        pal = None
    else:
        pal = ev_by_id[PALMEIRAS]
    if pal is not None:
        # MSport de-vigged 1X2 (comparison only): H 1.59 / D 3.50 / A 5.20
        p_win, p_draw = 0.568, 0.258
        no_bet = {
            "eventId": PALMEIRAS, "home": pal["home"], "away": pal["away"],
            "league": pal["league"], "kickoff_wat": pal["kickoff_wat"],
            "level": "U20", "verdict": "NO_BET",
            "no_bet_reason_code": "data_void",
            "market": None, "market_family": None, "market_id": None,
            "outcome": None, "specifier": "", "odds": None, "confidence": None,
            "implied_prob": None, "raw_prob": None, "raw_edge": None,
            "value_edge": None, "edge_basis": None,
            "rationale": ("Bookie offers only Odd/Even and Win-to-Nil prop markets for this "
                          "U20 cup fixture (9 markets; no 1X2, Double Chance, Draw No Bet, Handicap "
                          "or Over/Under) — no priceable market under the 16-family driver (data_void). "
                          "U20 Copa do Brasil FINAL, single match at Arena Barueri; Palmeiras 5-0 last 5 "
                          "(3.0 scored / 0.6 conceded), Atletico 3-2-0 (1.8 / 0.8); ScoreProb 58/26/16. "
                          "Previews: 10 found (onefootball, sportradar, tiplocked, scoreprob, falconscores). "
                          "MSport 1X2 (comparison only) Home 1.59 / Draw 3.50 / Away 5.20."),
            "bookAs": None, "flag_for_oddsportal": False,
            "evaluated_families": no_bet_families(),
            "score_breakdown": None, "combined_score": None,
            "p_win": p_win, "p_draw": p_draw, "pivoted": False, "thin_data": True,
            "previews_found": 10, "goal_verifier": None,
            "original_under_market": None,
        }
        verdicts.append(no_bet)
        verdicts.sort(key=lambda v: v["kickoff_wat"])

    ME.VERDICTS_BY_ID = {v["eventId"]: v for v in verdicts}
    atomic_write(os.path.join(RUN, "early_verdicts.json"),
                 {"date": DATE, "run": "early_pass", "generated_at_utc": ts(),
                  "verdicts": verdicts})
    legs = [ME.leg(v) for v in ME.ranked_verdicts(
        "overnight",
        [v for v in verdicts if v.get("verdict") == "SELECTION"])]
    s = ME.slip_doc("Overnight", "Overnight", legs,
                    hit_rate_note="All early selections as one slip (pre-verifier board); "
                                  "the post-verifier rebuild keeps supported legs only.")
    atomic_write(os.path.join(RUN, "early_slips.json"),
                 {"date": DATE, "run": "early_pass", "generated_at_utc": ts(),
                  "hit_rate_method": "product of leg win probabilities (raw_prob/100; p_win for DNB legs, whose raw_prob is the not-lose probability)",
                  "slips": [s]})

    dropped = [{"eventId": e["eventId"],
                "match": f"{e['home']} v {e['away']}",
                "league": e["league"], "kickoff_wat": e["kickoff_wat"],
                "reason": "phantom 11111111 eventId — no Sportradar record; "
                          "validator structural FAIL (NE6); dropped at acquisition"}
               for e in ev_list if str(e["eventId"]).startswith(PHANTOM_PREFIX)]
    atomic_write(os.path.join(RUN, "early_board_stage.json"),
                 {"date": DATE, "run": "early_pass", "generated_at_utc": ts(),
                  "selections": len(legs), "no_bets": len(verdicts) - len(legs),
                  "dropped_phantoms": dropped,
                  "overnight": {"legs": len(legs), "combined_odds": s["combined_odds"],
                                "estimated_hit_rate": s["estimated_hit_rate"]}})
    print(f"staged {len(verdicts)} verdicts ({len(legs)} selections + {len(verdicts) - len(legs)} no-bet); "
          f"dropped {len(dropped)} phantoms")
    print(f"Overnight (pre-verifier): {len(legs)} legs, combined odds {s['combined_odds']}, "
          f"est hit rate {s['estimated_hit_rate']:.2%}")
    for d in dropped:
        print(f"  DROPPED phantom {d['eventId']} {d['match']}")
    print("Wrote early_verdicts.json, early_slips.json, early_board_stage.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
