"""Early-board integrity shadow (record-only, 19 Dec 2026, Owner H).

Four integrity lessons from the early board, instrumented as shadow
records only. Nothing here selects, gates, books, labels or mutates a
verdict; rows carry record_only=true and no selectable fields, and the
only output is a sidecar file (early_integrity_shadow.json). A flag is
evidence for a human decision, never a doctrine change by itself.

1. Verifier swap record coherence. On a SWAP the verdict fields are the
   final pick and goal_verifier.swap holds the original (goal_verifier
   swap-record semantics). Flag a swap with no original record, no
   swap-target audit, a final pick identical to the original, a swap
   record on a non-swap action, or bookAs disagreeing with the final
   pick. Any of those makes the swap irreversible or unauditable from
   the board alone.
2. Lambda inconsistency flag. The model lambdas ride in the rationale
   text and the family reasons, not as structured fields, so a split
   that does not sum to its total, half lambdas that do not sum to the
   total, or a model total far from the book-implied total can ship
   unnoticed. Flag only; thresholds are instrumentation, not doctrine.
3. Handicap win/push/lose split. raw_prob on a handicap pick is the
   cover probability (win + half the push, the goat_pricing
   ah_cover_prob convention), so win = raw - push/2 and
   lose = 100 - raw - push/2.
   Record the three-way split explicitly and flag a missing push on a
   push-capable line or a recorded split that does not sum to 100.
4. Second-half game-state shadow. A 2nd-half pick is priced off a
   static half lambda; the game state at half time (who leads) is what
   actually drives second-half goals. Record the half-time state
   probabilities implied by the half lambdas (split home/away by the
   full-match lambda share, stated as an assumption) beside the pick,
   so a later review can score whether state, not lambda, explained
   the result. Shadow only; no price or pick is changed.
"""
import json
import math
import os
import re
import stat
import sys
import tempfile
from collections import Counter

# Instrumentation thresholds (shadow flags only, never gates).
LAMBDA_SUM_TOL = 0.03        # rationale lambdas print to 2dp
LAMBDA_BOOK_DIVERGENCE = 0.75  # goals, model total vs book-implied
SPLIT_SUM_TOL_PCT = 0.5

_LAMBDA_RE = re.compile(
    r"Model lambda H ([0-9.]+) / A ([0-9.]+) \(total ([0-9.]+); "
    r"book-implied total ([0-9.]+|n/a)")
_HALVES_RE = re.compile(r"Half lambdas 1H ([0-9.]+) / 2H ([0-9.]+)")
_SECOND_HALF_RE = re.compile(r"2nd-half lambda ([0-9.]+)")
_TOTAL_RE = re.compile(r"lambda_total ([0-9.]+)")
_SWAP_TARGET_RE = re.compile(r"swap to (.+?) @[0-9.]+")

_HANDICAP_FAMILIES = ("asian_handicap", "handicap_3way", "handicap")
_SECOND_HALF_FAMILIES = ("second_half_goals", "halves")


def atomic_write_json(path, data):
    """Write data as JSON to path through an exclusive temp inode.

    Inputs: target path and JSON serialisable data. Outputs: none.
    Failure behaviour: data is serialised first, so unserialisable
    data raises before the target folder is touched. The temp is an
    exclusive mkstemp inode in the target folder, so a planted link
    at the old fixed temp name or at the target is never written
    through. Existing permission bits are preserved with special
    bits masked, a new file gets 0o644, and a failed write removes
    only its own temp, keeps the old target, and re-raises. No
    folder is created, so a missing target folder raises as the old
    open did. Bytes are json.dump with indent 1 and default
    ensure_ascii, exactly as before.
    """
    text = json.dumps(data, indent=1)
    folder = os.path.dirname(os.path.abspath(path))
    try:
        st = os.lstat(path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder,
                               prefix=".early-integrity-shadow-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _num(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _lambdas(v):
    """(lh, la, total, book_total, l1, l2) from structured fields first,
    then the rationale / family-reason text the engine actually writes.
    Missing stays None; nothing is invented."""
    lh = _num(v.get("lambda_home")) or _num(v.get("lh"))
    la = _num(v.get("lambda_away")) or _num(v.get("la"))
    total = _num(v.get("lambda_total")) or _num(v.get("lam"))
    book = _num(v.get("lambda_book")) or _num(v.get("lam_book"))
    l1 = _num(v.get("lambda_1h")) or _num(v.get("l1"))
    l2 = _num(v.get("lambda_2h")) or _num(v.get("l2"))
    m = _LAMBDA_RE.search(str(v.get("rationale") or ""))
    if m:
        lh = lh if lh is not None else float(m.group(1))
        la = la if la is not None else float(m.group(2))
        total = total if total is not None else float(m.group(3))
        if book is None and m.group(4) != "n/a":
            book = float(m.group(4))
    fams = v.get("evaluated_families") or {}
    if isinstance(fams, dict):
        def _reason(key):
            fam = fams.get(key)
            if isinstance(fam, dict):
                return str(fam.get("reason") or "")
            return str(fam or "")
        m = _HALVES_RE.search(_reason("halves"))
        if m:
            l1 = l1 if l1 is not None else float(m.group(1))
            l2 = l2 if l2 is not None else float(m.group(2))
        if total is None:
            m = _TOTAL_RE.search(_reason("totals"))
            if m:
                total = float(m.group(1))
        second = _reason("second_half_goals")
        m = _SECOND_HALF_RE.search(second)
        if m and l2 is None:
            l2 = float(m.group(1))
    return lh, la, total, book, l1, l2


def _swap_coherence(v):
    flags = []
    gv = v.get("goal_verifier") if isinstance(v.get("goal_verifier"), dict) else {}
    action = gv.get("action")
    swap = gv.get("swap") if isinstance(gv.get("swap"), dict) else None
    final = (v.get("market"), v.get("outcome"), v.get("specifier") or "")
    if action == "SWAP":
        if not swap or not swap.get("market") or not swap.get("outcome"):
            flags.append("swap_missing_original_record")
        else:
            original = (swap.get("market"), swap.get("outcome"),
                        swap.get("specifier") or "")
            if original == final:
                flags.append("swap_final_equals_original")
        reason = str((swap or {}).get("reason") or gv.get("reason") or "")
        m = _SWAP_TARGET_RE.search(reason)
        if m:
            target = m.group(1).strip().lower()
            final_text = ("%s %s" % (final[0] or "", final[1] or "")).lower()
            # Token overlap, not substring: a legit target is named in
            # shorthand ("Handicap Home (+1.5)") against the final
            # market/outcome pair ("Asian Handicap" / "Home +1.5").
            tokens = [t.strip("()") for t in target.split() if len(t) > 2]
            hits = sum(1 for t in tokens if t in final_text)
            if tokens and hits < (len(tokens) + 1) // 2:
                flags.append("swap_target_not_applied")
        if not isinstance(gv.get("swap_target_audit"), dict):
            flags.append("swap_missing_target_audit")
    elif swap:
        flags.append("swap_record_without_swap_action")
    book_as = v.get("bookAs") if isinstance(v.get("bookAs"), dict) else None
    if book_as and v.get("verdict") == "SELECTION":
        booked = (book_as.get("market_name"), book_as.get("selection_desc"),
                  book_as.get("specifier") or "")
        if booked != final:
            flags.append("bookas_mismatch_final_pick")
    return {"action": action, "coherent": not flags, "flags": flags}


def _lambda_check(v, lh, la, total, book, l1, l2):
    flags = []
    if lh is None or la is None:
        # Early verdicts record lambda_total (and the 2H lambda) but no
        # home/away split: that is a narrower, honest gap.
        flags.append("lambda_split_not_recorded" if total is not None
                     else "lambda_not_recorded")
    else:
        if lh <= 0 or la <= 0:
            flags.append("lambda_non_positive")
        if total is not None and abs(lh + la - total) > LAMBDA_SUM_TOL:
            flags.append("lambda_split_total_mismatch")
        if (total is not None and book is not None
                and abs(total - book) > LAMBDA_BOOK_DIVERGENCE):
            flags.append("lambda_book_model_divergence")
    if (l1 is not None and l2 is not None and total is not None
            and abs(l1 + l2 - total) > LAMBDA_SUM_TOL):
        flags.append("lambda_halves_total_mismatch")
    if l2 is not None and total is not None and l2 > total + LAMBDA_SUM_TOL:
        flags.append("lambda_second_half_above_total")
    return {"lambda_home": lh, "lambda_away": la, "lambda_total": total,
            "lambda_book_total": book, "lambda_1h": l1, "lambda_2h": l2,
            "flags": flags}


def _is_handicap(v):
    fam = str(v.get("market_family") or "").strip().lower()
    return fam in _HANDICAP_FAMILIES or "handicap" in str(
        v.get("market") or "").lower()


def _handicap_split(v):
    if not _is_handicap(v) or v.get("verdict") != "SELECTION":
        return None
    flags = []
    raw = _num(v.get("raw_prob"))          # cover probability, pct
    push = _num(v.get("p_push"))           # fraction, as the engine writes it
    push_pct = _num(v.get("p_push_pct"))
    if push_pct is None and push is not None:
        push_pct = push * 100.0 if push <= 1.0 else push
    win_pct = lose_pct = None
    if push_pct is None:
        flags.append("handicap_push_not_recorded")
    elif raw is None:
        flags.append("handicap_raw_not_recorded")
    else:
        win_pct = round(raw - push_pct / 2.0, 2)
        lose_pct = round(100.0 - raw - push_pct / 2.0, 2)
        push_pct = round(push_pct, 2)
        if win_pct < 0 or lose_pct < 0 or push_pct < 0:
            flags.append("handicap_split_negative")
    recorded = [_num(v.get(k)) for k in
                ("p_win_pct", "p_push_pct", "p_lose_pct")]
    if all(x is not None for x in recorded):
        if abs(sum(recorded) - 100.0) > SPLIT_SUM_TOL_PCT:
            flags.append("handicap_recorded_split_sum_mismatch")
    return {"basis": "raw_prob_is_cover_win_plus_half_push", "p_win_pct": win_pct,
            "p_push_pct": push_pct, "p_lose_pct": lose_pct, "flags": flags}


def _poisson(k, lam):
    return math.exp(-lam) * lam ** k / math.factorial(k)


def _second_half_game_state(v, lh, la, l1, l2):
    fam = str(v.get("market_family") or "").strip().lower()
    market = str(v.get("market") or "").lower()
    if v.get("verdict") != "SELECTION" or (
            fam not in _SECOND_HALF_FAMILIES
            and "2nd half" not in market and "second half" not in market):
        return None
    flags = []
    if l2 is None:
        flags.append("second_half_lambda_not_recorded")
    if l1 is None or lh is None or la is None or (lh + la) <= 0:
        flags.append("second_half_game_state_not_computable")
        return {"record_only": True, "lambda_1h": l1, "lambda_2h": l2,
                "p_home_leading_ht": None, "p_level_ht": None,
                "p_away_leading_ht": None,
                "p_2h_goal": (round(1.0 - math.exp(-l2), 4)
                              if l2 is not None else None),
                "flags": flags}
    # Assumption, stated on the record: the 1H total splits home/away in
    # the full-match lambda share. Half-time state from that grid.
    h1 = l1 * lh / (lh + la)
    a1 = l1 - h1
    p_home = p_level = p_away = 0.0
    for h in range(9):
        for a in range(9):
            p = _poisson(h, h1) * _poisson(a, a1)
            if h > a:
                p_home += p
            elif h == a:
                p_level += p
            else:
                p_away += p
    return {"record_only": True,
            "assumption": "1h_total_split_by_full_match_lambda_share",
            "lambda_1h": l1, "lambda_2h": l2,
            "lambda_1h_home": round(h1, 3), "lambda_1h_away": round(a1, 3),
            "p_home_leading_ht": round(p_home, 4),
            "p_level_ht": round(p_level, 4),
            "p_away_leading_ht": round(p_away, 4),
            "p_2h_goal": (round(1.0 - math.exp(-l2), 4)
                          if l2 is not None else None),
            "flags": flags}


def integrity_row(v):
    """One record-only integrity row. Pure: the verdict is not mutated
    and no selectable field is emitted."""
    lh, la, total, book, l1, l2 = _lambdas(v)
    return {
        "record_only": True,
        "eventId": v.get("eventId"),
        "home": v.get("home"), "away": v.get("away"),
        "swap": _swap_coherence(v),
        "lambda": _lambda_check(v, lh, la, total, book, l1, l2),
        "handicap_split": _handicap_split(v),
        "second_half_game_state": _second_half_game_state(v, lh, la, l1, l2),
    }


def integrity_rows(verdicts):
    return [integrity_row(v) for v in verdicts or []
            if isinstance(v, dict) and v.get("eventId")]


def summarise(rows):
    counts = Counter()
    for row in rows:
        for section in ("swap", "lambda", "handicap_split",
                        "second_half_game_state"):
            block = row.get(section)
            if isinstance(block, dict):
                counts.update(block.get("flags") or [])
    return {
        "record_only": True,
        "fixtures": len(rows),
        "flagged_fixtures": sum(
            1 for row in rows
            if any(isinstance(row.get(s), dict) and row[s].get("flags")
                   for s in ("swap", "lambda", "handicap_split",
                             "second_half_game_state"))),
        "swaps": sum(1 for r in rows if r["swap"]["action"] == "SWAP"),
        "handicap_splits": sum(1 for r in rows if r["handicap_split"]),
        "second_half_states": sum(
            1 for r in rows if r["second_half_game_state"]),
        "flag_counts": dict(sorted(counts.items())),
    }


def run(run_dir, out_dir=None):
    """Write the sidecar beside early_verdicts.json. Fail-open: a
    missing input is reported, never raised, and the verdicts file is
    only read."""
    src = os.path.join(run_dir, "early_verdicts.json")
    if not os.path.exists(src):
        return {"record_only": True, "status": "inputs_missing"}
    with open(src, encoding="utf-8") as handle:
        doc = json.load(handle)
    verdicts = doc.get("verdicts") if isinstance(doc, dict) else doc
    rows = integrity_rows(verdicts)
    summary = summarise(rows)
    summary["status"] = "ok"
    out = os.path.join(out_dir or run_dir, "early_integrity_shadow.json")
    atomic_write_json(out, {"summary": summary, "rows": rows})
    return summary


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: early_integrity_shadow.py <run_dir> [out_dir]")
        raise SystemExit(2)
    print(json.dumps(run(sys.argv[1],
                         sys.argv[2] if len(sys.argv) > 2 else None),
                     indent=1))
