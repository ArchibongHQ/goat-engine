#!/usr/bin/env python3
"""News ablation tooling + shadow record (delta slice D, 14 Dec 2026).

Question it answers, shadow-only: would the board's picks/ranking
change if the news component carried no information? For every
SELECTION verdict with a numeric score_breakdown, recompute the
combined score with news neutralised to NEWS_NEUTRAL (50 = "none",
the analyse_batch convention) using the weights stamped on the
breakdown itself (F-354: never the shell env), then compare:

- score with news vs without (delta attributable to news),
- rank among selections with vs without,
- top-N membership with vs without (default N=20, the board list),
- candidate pick with vs without, when a verdict carries a
  ``candidates`` list whose entries have score_breakdown/combined
  components (argmax combined score both ways).

SHADOW ONLY: this module never mutates verdicts, never changes a
pick, and its record is evidence for a later promotion decision
(news weight kept / cut), exactly like other shadow wires. A verdict
without a usable breakdown is recorded as skipped with the reason,
never silently dropped from the count.

Run: python3 news_ablation.py verdicts.json [--out PATH] [--top-n 20]
Writes news_ablation_shadow.json beside the input by default.

Wiring (14 Dec 2026, issue #296): merge_main calls run_shadow()
after the live picks settle (after p0_live and the P1 shadows), so
every board run leaves a news_ablation_shadow.json sidecar in the
run folder. Fail-open and record-only: run_shadow never raises and
never mutates its input, so a shadow error can never block delivery.
Kill switch: GOAT_NEWS_ABLATION_SHADOW=0 (also off/false/no/empty).
The explicit CLI above is an operator action and ignores the switch.

Verdict stamping (14 Dec 2026): the first wired run scored rank
changes on fallback weights with candidates_scored=0 on every row —
verdicts carried neither stamped weights nor a candidates list, so
pick_changed was vacuous. merge_main therefore calls
stamp_verdicts(verdicts, candidates_by_eid) first: it stamps the
weights each breakdown's own total proves (see infer_weights) and a
slim scored-candidates list per selection, so the sidecar — and any
later CLI re-run on verdicts.json — measures a real pick change.
Stamping is record-only: no pick, score or ranking field is touched.
"""
import argparse
import copy
import json
import os
import stat
import sys
import tempfile
from datetime import datetime, timezone

NEWS_NEUTRAL = 50.0
COMPONENTS = ("edge", "confidence", "data", "lowvar", "news")
KILL_ENV = "GOAT_NEWS_ABLATION_SHADOW"
SIDECAR_NAME = "news_ablation_shadow.json"


def shadow_enabled(env=None):
    """Kill switch, same convention as p1_shadow_wiring.enabled():
    unset = on; 0/off/false/no/empty = off."""
    val = (os.environ if env is None else env).get(KILL_ENV)
    if val is None:
        return True
    return str(val).strip().lower() not in ("0", "off", "false", "no", "")


def _num(x):
    if isinstance(x, bool) or x is None:
        return None
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _weights(bd):
    """Stamped weights from the breakdown; None when absent/incomplete
    (pre-F-354 boards: caller falls back to goat_scoring weights and
    records that it did)."""
    w = bd.get("weights") if isinstance(bd, dict) else None
    if not isinstance(w, dict):
        return None
    out = {k: _num(w.get(k)) for k in COMPONENTS}
    return out if all(v is not None for v in out.values()) else None


# A breakdown total is the weighted sum of components rounded to
# 1dp, itself rounded to 2dp, so a recomputation from the recorded
# components lands within ~0.06 of the recorded total when the
# weights are the ones that produced it.
_TOTAL_TOL = 0.06
# Neutralising news moves a candidate's combined score by
# w_news * (50 - news); with news in [0, 100] and w_news = 0.10 the
# relative shift between two candidates is at most 10 points, so a
# candidate more than 10 below the fixture's best total can win the
# argmax neither with nor without news. stamp_verdicts keeps only
# that window: the argmax both ways is exact, verdicts.json stays
# slim, and candidates_scored counts the retained, winnable pool.
_ARGMAX_WINDOW = 10.0


def _weight_sets():
    """The two legal combined-weight sets, from their single home."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import goat_scoring as gs
    return [dict(zip(COMPONENTS, gs.COMBINED_WEIGHTS_OFF)),
            dict(zip(COMPONENTS, gs.COMBINED_WEIGHTS_ON))]


def infer_weights(bd):
    """Weights a breakdown provably used, or None.

    Already-stamped weights win. Otherwise the recorded total is the
    evidence: exactly one of the two legal weight sets (Phase 7 OFF /
    ON) must reproduce it within rounding. Both matching (lowvar ~0,
    the sets are indistinguishable) or neither matching (components
    mutated after scoring) returns None — the caller leaves the
    breakdown unstamped and ablate() records its fallback honestly,
    rather than stamping a guess. Merge-time combined_weights() is
    NOT used: the merge process env need not match the batch env
    that scored the candidates (14 Dec: candidate totals reproduce
    under ON, most verdict totals under OFF)."""
    stamped = _weights(bd)
    if stamped is not None:
        return stamped
    if not isinstance(bd, dict):
        return None
    total = _num(bd.get("total"))
    comps = {k: _num(bd.get(k)) for k in COMPONENTS}
    if total is None or any(v is None for v in comps.values()):
        return None
    matches = [w for w in _weight_sets()
               if abs(sum(w[k] * comps[k] for k in COMPONENTS)
                      - total) <= _TOTAL_TOL]
    return matches[0] if len(matches) == 1 else None


def _candidate_breakdown(c):
    """Normalise the batch candidate shapes to (candidate, breakdown):
    batches 1-3 nest score.breakdown, batch 4 wraps the candidate in
    ref{}, batches 5-6 carry score_breakdown at top level."""
    if not isinstance(c, dict):
        return None, None
    if isinstance(c.get("ref"), dict):
        merged = dict(c["ref"])
        merged.update({k: v for k, v in c.items()
                       if k not in ("ref", "edge") and v is not None})
        c = merged
    bd = (c.get("score") or {}).get("breakdown") \
        or c.get("score_breakdown")
    return c, bd if isinstance(bd, dict) else None


def _slim_candidates(rec):
    """Scored, winnable candidates from one fixture's candidate
    record ({cands: [...]} or a bare list), slimmed to what the
    ablation reads. Only candidates whose breakdown is complete and
    whose weights infer_weights can prove are kept — anything else
    ablate() would skip anyway. Sorted best-total first."""
    cands = rec.get("cands") if isinstance(rec, dict) else rec
    slim = []
    for c in cands or []:
        c, bd = _candidate_breakdown(c)
        if c is None or bd is None:
            continue
        comps = {k: _num(bd.get(k)) for k in COMPONENTS}
        if any(v is None for v in comps.values()):
            continue
        w = infer_weights(bd)
        if w is None:
            continue
        total = _num(bd.get("total"))
        if total is None:
            total = round(sum(w[k] * comps[k] for k in COMPONENTS), 2)
        slim.append({
            "market": c.get("market_name") or c.get("market"),
            "outcome": c.get("outcome"),
            "specifier": c.get("specifier") or "",
            "score_breakdown": dict(comps, total=total, weights=w),
        })
    if not slim:
        return []
    best = max(s["score_breakdown"]["total"] for s in slim)
    kept = [s for s in slim
            if s["score_breakdown"]["total"] >= best - _ARGMAX_WINDOW]
    kept.sort(key=lambda s: -s["score_breakdown"]["total"])
    return kept


def stamp_verdicts(verdicts, candidates_by_eid):
    """Stamp weights + scored candidates into SELECTION verdicts.

    Record-only and fail-open per verdict: a verdict that cannot be
    stamped is left exactly as it was and counted, never raised on.
    Existing stamped weights and an existing candidates list are
    never overwritten. No pick/score/rank field is touched, so the
    shipped board cannot change. Returns a counts summary."""
    summary = {"verdicts": 0, "weights_stamped": 0,
               "weights_unproven": 0, "candidates_stamped": 0,
               "candidates_total": 0, "errors": 0}
    for v in verdicts or []:
        if not isinstance(v, dict) or v.get("verdict") != "SELECTION":
            continue
        summary["verdicts"] += 1
        try:
            bd = v.get("score_breakdown")
            if isinstance(bd, dict) and _weights(bd) is None:
                w = infer_weights(bd)
                if w is None:
                    summary["weights_unproven"] += 1
                else:
                    bd["weights"] = w
                    summary["weights_stamped"] += 1
            if not v.get("candidates"):
                rec = (candidates_by_eid or {}).get(v.get("eventId"))
                slim = _slim_candidates(rec) if rec else []
                if slim:
                    v["candidates"] = slim
                    summary["candidates_stamped"] += 1
                    summary["candidates_total"] += len(slim)
        except Exception:  # noqa: BLE001 - stamping never blocks delivery
            summary["errors"] += 1
    return summary


def _fallback_weights():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import goat_scoring as gs
    w_e, w_c, w_d, w_l, w_n = gs.combined_weights()
    return {"edge": w_e, "confidence": w_c, "data": w_d,
            "lowvar": w_l, "news": w_n}


def score_with_news(bd, news_value, weights):
    """Combined total from breakdown components with news replaced."""
    total = 0.0
    for k in COMPONENTS:
        v = news_value if k == "news" else _num(bd.get(k))
        if v is None:
            return None
        total += weights[k] * v
    return round(total, 2)


def _candidate_pick(candidates, neutralise):
    """Argmax-combined candidate key, with news as-is or neutralised.
    Returns (key, scored_count) or (None, 0)."""
    best, best_score, scored = None, None, 0
    for c in candidates or []:
        if not isinstance(c, dict):
            continue
        bd = c.get("score_breakdown") or {}
        w = _weights(bd)
        if w is None:
            continue
        news = _num(bd.get("news"))
        if news is None:
            continue
        s = score_with_news(bd, NEWS_NEUTRAL if neutralise else news, w)
        if s is None:
            continue
        scored += 1
        # Specifier separates lines of one market (Over 2.5 vs 3.5);
        # absent on pre-stamp records, where the key is unchanged.
        key = "%s|%s|%s" % (c.get("market"), c.get("specifier") or "",
                            c.get("outcome"))
        if best_score is None or s > best_score:
            best, best_score = key, s
    return best, scored


def ablate(verdicts, top_n=20):
    """Shadow record for a verdict list. Pure: input is not mutated."""
    rows, skipped = [], []
    fallback = None
    for v in verdicts or []:
        if not isinstance(v, dict) or v.get("verdict") != "SELECTION":
            continue
        bd = v.get("score_breakdown") or {}
        news = _num(bd.get("news"))
        if news is None:
            skipped.append({"eventId": v.get("eventId"),
                            "reason": "no numeric news component"})
            continue
        w = _weights(bd)
        weights_source = "stamped"
        if w is None:
            if fallback is None:
                fallback = _fallback_weights()
            w, weights_source = fallback, "goat_scoring_fallback"
        with_news = score_with_news(bd, news, w)
        without = score_with_news(bd, NEWS_NEUTRAL, w)
        if with_news is None or without is None:
            skipped.append({"eventId": v.get("eventId"),
                            "reason": "incomplete score_breakdown"})
            continue
        pick_with, n_cand = _candidate_pick(v.get("candidates"), False)
        pick_without, _ = _candidate_pick(v.get("candidates"), True)
        rows.append({
            "eventId": v.get("eventId"), "home": v.get("home"),
            "away": v.get("away"), "market": v.get("market"),
            "outcome": v.get("outcome"), "news": news,
            "news_weight": w["news"], "weights_source": weights_source,
            "score_with_news": with_news,
            "score_without_news": without,
            "news_delta": round(with_news - without, 2),
            "candidates_scored": n_cand,
            "pick_with_news": pick_with,
            "pick_without_news": pick_without,
            "pick_changed_without_news": bool(
                pick_with and pick_without and pick_with != pick_without),
        })
    for field, rank_field in (("score_with_news", "rank_with_news"),
                              ("score_without_news", "rank_without_news")):
        for i, r in enumerate(sorted(rows, key=lambda r: -r[field]), 1):
            r[rank_field] = i
    for r in rows:
        r["rank_changed_without_news"] = (
            r["rank_with_news"] != r["rank_without_news"])
        r["topn_with_news"] = r["rank_with_news"] <= top_n
        r["topn_without_news"] = r["rank_without_news"] <= top_n
        r["topn_changed_without_news"] = (
            r["topn_with_news"] != r["topn_without_news"])
    return {
        "kind": "news_ablation_shadow",
        "shadow_only": True,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(
            timespec="seconds").replace("+00:00", "Z"),
        "news_neutral": NEWS_NEUTRAL, "top_n": top_n,
        "selections_scored": len(rows), "selections_skipped": len(skipped),
        "rank_changed": sum(r["rank_changed_without_news"] for r in rows),
        "topn_changed": sum(r["topn_changed_without_news"] for r in rows),
        "pick_changed": sum(r["pick_changed_without_news"] for r in rows),
        "mean_abs_news_delta": (round(
            sum(abs(r["news_delta"]) for r in rows) / len(rows), 3)
            if rows else None),
        "rows": rows, "skipped": skipped,
    }


def _write_record(record, out):
    """Write the sidecar record as JSON through an exclusive temp inode.

    Inputs: the record dict and the target path.
    Outputs: none. Failure behaviour: the temp is an exclusive
    mkstemp inode in the target folder, so a planted link at the
    old fixed temp name or at the target is never written through.
    Existing permission bits are preserved with special bits
    masked, a new file gets 0o644, and a failed write removes
    only its own temp, keeps the old target, and re-raises. No
    folder is created. Bytes stay json.dumps indent 1, sort_keys
    True, utf-8, no trailing newline, as before.
    """
    data = json.dumps(record, indent=1,
                      sort_keys=True).encode("utf-8")
    folder = os.path.dirname(os.path.abspath(out))
    try:
        st = os.lstat(out)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".news-ablation-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, out)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def run_shadow(run_dir, verdicts, top_n=20, env=None):
    """Board-path entry point (merge_main): record-only, fail-open.

    Writes SIDECAR_NAME into run_dir and returns a small summary for
    the merge log. Never raises and never mutates ``verdicts`` (the
    ablation runs on a deep copy, so even a future ablate() change
    cannot reach the live board). Kill switch off = no file written.
    On error the summary carries only the exception TYPE, never its
    message (which could carry a credential or path detail)."""
    if not shadow_enabled(env):
        return {"enabled": False, "path": None, "error": None}
    out = os.path.join(run_dir, SIDECAR_NAME)
    try:
        record = ablate(copy.deepcopy(verdicts), top_n=top_n)
        _write_record(record, out)
    except Exception as exc:  # noqa: BLE001 - shadow never blocks delivery
        return {"enabled": True, "path": None,
                "error": type(exc).__name__}
    return {"enabled": True, "path": out, "error": None,
            "selections_scored": record["selections_scored"],
            "selections_skipped": record["selections_skipped"],
            "rank_changed": record["rank_changed"],
            "topn_changed": record["topn_changed"],
            "pick_changed": record["pick_changed"]}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("verdicts", help="verdicts.json path")
    ap.add_argument("--out", default=None)
    ap.add_argument("--top-n", type=int, default=20)
    args = ap.parse_args(argv)
    with open(args.verdicts, encoding="utf-8") as fh:
        data = json.load(fh)
    verdicts = data.get("verdicts", data) if isinstance(data, dict) else data
    record = ablate(verdicts, top_n=args.top_n)
    out = args.out or os.path.join(
        os.path.dirname(os.path.abspath(args.verdicts)), SIDECAR_NAME)
    _write_record(record, out)
    print("news ablation shadow: %d scored, %d skipped, rank changed "
          "%d, top-%d changed %d, pick changed %d -> %s"
          % (record["selections_scored"], record["selections_skipped"],
             record["rank_changed"], args.top_n, record["topn_changed"],
             record["pick_changed"], out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
