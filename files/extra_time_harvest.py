"""Record extra time and shootout rows that 90 minute grading correctly skips.

Purpose: lane 4415 in house harvest. Pure functions only. Nothing here grades
a 90 minute market, fetches, or invents a split the source did not give.
Missing splits are named in ``missing`` so a later fit can refuse by name.
"""
import copy
import re

_EXCLUDED_STATUS = ("walkover", "awarded", "abandoned", "cancelled", "canceled", "postponed")

def _pair(value):
    """Return {'home': int, 'away': int} from a source pair, else None."""
    if not isinstance(value, dict):
        return None
    home, away = value.get("home"), value.get("away")
    if isinstance(home, bool) or isinstance(away, bool):
        return None
    try:
        home, away = int(home), int(away)
    except (TypeError, ValueError):
        return None
    if home < 0 or away < 0:
        return None
    return {"home": home, "away": away}

def _base(source, source_id, fetched_at):
    return {"source": source, "source_id": str(source_id) if source_id is not None else None,
            "fetched_at": fetched_at, "graded_90min": False, "excluded": False,
            "exclusion_reason": None, "missing": []}

def harvest_gismo_match(match, fetched_at=None, two_legged_aggregate_no_extra_time=False):
    """Harvest one gismo match dict, or None when it never reached extra time.

    Inputs: raw match with periods/result as results_fetch sees them.
    Output: one record dict, excluded rows included with a named reason.
    Failure behaviour: malformed pairs become named missing splits, never zeros.
    The input is never mutated, so 90 minute grading is unchanged by construction.
    """
    if not isinstance(match, dict):
        return None
    periods = match.get("periods") if isinstance(match.get("periods"), dict) else {}
    result = match.get("result") if isinstance(match.get("result"), dict) else {}
    period = result.get("period")
    reached = period in ("ot", "ap") or "ot" in periods or "ap" in periods
    status = match.get("status")
    status = status.get("name") if isinstance(status, dict) else status
    excluded_reason = None
    if match.get("walkover"):
        excluded_reason = "walkover"
    elif isinstance(status, str):
        low = status.lower()
        excluded_reason = next((w for w in _EXCLUDED_STATUS if w in low), None)
    if two_legged_aggregate_no_extra_time:
        excluded_reason = "two_legged_aggregate_no_extra_time"
    if match.get("simulated"):
        excluded_reason = "simulated"
    if not reached and not excluded_reason:
        return None
    rec = _base("gismo", match.get("_id") or match.get("id"), fetched_at)
    rec["raw_period_fields"] = {"periods": copy.deepcopy(periods), "result": copy.deepcopy(result)}
    rec["regular_time_score"] = _pair(periods.get("ft"))
    if rec["regular_time_score"] is None:
        rec["missing"].append("regular_time_split_missing")
    after_et = _pair(periods.get("ot"))
    rec["score_after_extra_time"] = after_et
    if after_et and rec["regular_time_score"]:
        rec["extra_time_goals"] = {"home": after_et["home"] - rec["regular_time_score"]["home"],
                                   "away": after_et["away"] - rec["regular_time_score"]["away"]}
        if min(rec["extra_time_goals"].values()) < 0:
            rec["extra_time_goals"] = None
            rec["missing"].append("extra_time_split_inconsistent")
    else:
        rec["extra_time_goals"] = None
        if period == "ot":
            rec["missing"].append("extra_time_split_missing")
    rec["shootout_score"] = _pair(periods.get("ap"))
    if rec["shootout_score"]:
        h, a = rec["shootout_score"]["home"], rec["shootout_score"]["away"]
        rec["shootout_winner"] = "home" if h > a else "away" if a > h else None
        if rec["shootout_winner"] is None:
            rec["missing"].append("shootout_winner_undecided")
    else:
        rec["shootout_winner"] = None
        if period == "ap":
            rec["missing"].append("shootout_split_missing")
    if excluded_reason:
        rec["excluded"] = True
        rec["exclusion_reason"] = excluded_reason
    return rec

def harvest_betexplorer_row(row, fetched_at=None):
    """Harvest one BetExplorer row carrying an AET or AfP marker, else None.

    The marker proves extra time or penalties happened. It does not prove the
    period split, so the split is named missing, never reconstructed.
    """
    if not isinstance(row, dict):
        return None
    text = str(row.get("result_text") or row.get("result") or "")
    marker = next((m for m in ("AET", "AfP") if re.search(rf"\b{m}\b", text)), None)
    if not marker:
        return None
    rec = _base("betexplorer", row.get("id") or f"{row.get('date')}|{row.get('teams')}", fetched_at)
    rec.update({"marker": marker, "teams": row.get("teams"), "league": row.get("league"),
                "date": row.get("date"), "raw_period_fields": {"result_text": text},
                "regular_time_score": None, "score_after_extra_time": None,
                "extra_time_goals": None, "shootout_score": None, "shootout_winner": None})
    rec["missing"].append("period_split_missing")
    if marker == "AfP":
        rec["missing"].append("shootout_split_missing")
    return rec

def merge_harvest(existing, new):
    """Merge harvest records idempotently by source plus source id.

    First record wins. A duplicate harvest of the same row changes nothing.
    Rows without a source id are kept, never silently dropped.
    """
    out, seen = [], set()
    for rec in list(existing or []) + list(new or []):
        if not isinstance(rec, dict):
            continue
        key = (rec.get("source"), rec.get("source_id"))
        if key[1] is not None:
            if key in seen:
                continue
            seen.add(key)
        out.append(rec)
    return out
