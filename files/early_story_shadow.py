"""Early-pass story selector shadow (record-only, 11 Dec 2026).

Gap (PR #177 / F-319): after the early edge recalibration the early
driver still selects by max calibrated edge with no story input, so
claimed median value edge stays ~13 pts vs main ~3.4. The story
selector already runs LIVE at 22:00 (early cron, before the verifier)
but only feeds the verifier -- it never binds the early pick, and
build_early_analysis reads early_story/story_verdicts.json, a path
nothing writes (the cron writes <run>/story_verdicts.json, which the
main run later overwrites; D-56 stash-merge preserves early-only
verdicts for the main board, not for the early pick).

Structural fix, shadow first: this module compares, per early
fixture, the shipped max-edge pick against the story pick, applying
the unchanged Batch A gate rules to the story pick (confidence floor
40, raw-edge cap 25, positive calibrated edge). It logs what binding
the story pick WOULD have done. Record-only contract: rows carry
record_only=true and no selectable/confidence fields a driver could
ship; no driver imports this module (test-enforced). Nothing selects,
books or ships from here. Promotion bar (parent decision, after
>=7 shadow nights): story-pick median claimed edge materially below
max-edge median AND gate-pass rate >= max-edge gate-pass rate, then
wire binding in merge_early behind a flag, gate unchanged.
"""
import json
import os
import statistics
import sys

CONFIDENCE_FLOOR = 40.0   # Batch A, unchanged
RAW_EDGE_CAP = 25.0       # Batch A, unchanged


def _story_pick(sv):
    sel = (sv or {}).get("selection") or {}
    if not sel.get("market"):
        return None
    score = sel.get("score") or {}
    conf_adj = score.get("confidence_adj")
    p_fair = sel.get("p_fair")
    cal_edge = None
    if conf_adj is not None and p_fair is not None:
        cal_edge = round((float(conf_adj) - float(p_fair)) * 100.0, 2)
    return {
        "story": sel.get("story"),
        "market": sel.get("market"),
        "outcome": sel.get("outcome"),
        "specifier": sel.get("specifier") or "",
        "odds": sel.get("odds"),
        "confidence": (round(float(conf_adj) * 100.0, 2)
                       if conf_adj is not None else None),
        "raw_edge": sel.get("raw_edge_pts"),
        "calibrated_edge": cal_edge,
        "eligible": sel.get("eligible"),
    }


def gate_story_pick(pick):
    """Batch A rules on a story pick. Returns (pass, reasons)."""
    if not pick:
        return False, ["no_story_pick"]
    reasons = []
    if pick["confidence"] is None or pick["confidence"] < CONFIDENCE_FLOOR:
        reasons.append("below_confidence_floor")
    if pick["raw_edge"] is not None and pick["raw_edge"] > RAW_EDGE_CAP:
        reasons.append("raw_edge_quarantine")
    if pick["calibrated_edge"] is None or pick["calibrated_edge"] <= 0:
        reasons.append("no_positive_calibrated_edge")
    return (not reasons), reasons


def shadow_rows(early_verdicts, story_by_id):
    rows = []
    for v in early_verdicts or []:
        if not isinstance(v, dict) or not v.get("eventId"):
            continue
        pick = _story_pick((story_by_id or {}).get(v["eventId"]))
        passed, reasons = gate_story_pick(pick)
        same = bool(pick and pick["market"] == v.get("market")
                    and pick["outcome"] == v.get("outcome"))
        rows.append({
            "record_only": True,
            "eventId": v["eventId"],
            "home": v.get("home"), "away": v.get("away"),
            "early_pick": {"market": v.get("market"),
                           "outcome": v.get("outcome"),
                           "odds": v.get("odds"),
                           "value_edge": v.get("value_edge"),
                           "raw_edge": v.get("raw_edge"),
                           "confidence": v.get("confidence")},
            "story_pick": pick,
            "same_pick": same,
            "would_swap": bool(pick and not same and passed),
            "story_gate_pass": passed,
            "story_gate_reasons": reasons,
        })
    return rows


def summarise(rows):
    def med(vals):
        vals = [x for x in vals if x is not None]
        return round(statistics.median(vals), 2) if vals else None
    return {
        "record_only": True,
        "fixtures": len(rows),
        "with_story_pick": sum(1 for r in rows if r["story_pick"]),
        "same_pick": sum(1 for r in rows if r["same_pick"]),
        "would_swap": sum(1 for r in rows if r["would_swap"]),
        "story_gate_pass": sum(1 for r in rows if r["story_gate_pass"]),
        "early_value_edge_median": med(
            [r["early_pick"]["value_edge"] for r in rows]),
        "story_calibrated_edge_median": med(
            [(r["story_pick"] or {}).get("calibrated_edge")
             for r in rows]),
        "story_raw_edge_median": med(
            [(r["story_pick"] or {}).get("raw_edge") for r in rows]),
    }


def _label_market(label):
    """Minimal label -> (market, outcome) for early candidates, which
    carry labels only (build_early_analysis.label_to_book is the full
    map; importing that driver would execute it). Unknown -> (None,
    label): decide_pick label matching still applies."""
    s = str(label or "")
    if s.startswith("1X2 "): return ("1X2", s[4:])
    if s.startswith("DNB "): return ("Draw No Bet", s[4:])
    if s.startswith("DC "):
        return ("Double Chance", {"1X": "Home or Draw",
                "12": "Home or Away", "X2": "Draw or Away"}.get(s[3:], s[3:]))
    if s.startswith("AH "):
        side, text = s[3:].split(" ", 1)
        return ("Handicap", "%s (%s)" % (side, text))
    if s.startswith("BTTS"): return ("GG/NG", "Yes")
    if s.startswith(("Home Team Total Over ", "Away Team Total Over ")):
        side = "Home" if s.startswith("Home") else "Away"
        return ("%s O/U" % side, "Over " + s.rsplit(" ", 1)[1])
    if s.startswith("1H Over "): return ("1st Half - Over/Under", "Over " + s[8:])
    if s.startswith("2H Over "): return ("2nd Half - Total", "Over " + s[8:])
    if s == "Both Halves Under 1.5 - No": return ("Both Halves Under X.5", "No")
    if s.startswith("Win Either Half "):
        return ("%s To Win Either Half" % s[16:], "Yes")
    if s.startswith("Goal Bounds "): return ("Goal Bounds", s[12:])
    if s.startswith("Over "): return ("Over/Under", s)
    return (None, s)


def simulate_binding(candidates_by_id, story_by_id):
    """What main-style story binding WOULD pick from the early
    candidate pool: gs.decide_pick with Phase2/3/7 flags (the live
    cron flags), story handoff from the story record. Direct story
    pick binding is NOT the design -- dry-run 6-11 Dec: story pick
    calibrated edge median -7..-9, Batch A gate pass 0/49, because
    band-discounted confidence sits below de-vigged implied. Main
    binding survives via story-aligned fall-through over gated
    candidates; this simulates exactly that. Returns {eventId: sim}.
    Fail-open per fixture."""
    try:
        import goat_scoring as gs
    except Exception:
        return {}
    flags = ("GOAT_PHASE2_STORY_FIRST", "GOAT_PHASE3_EDGE_GATE",
             "GOAT_PHASE7_OBJECTIVE")
    saved = {f: os.environ.get(f) for f in flags}
    for f in flags:
        os.environ[f] = "1"
    out = {}
    try:
        for eid, rec in (candidates_by_id or {}).items():
            sv = (story_by_id or {}).get(eid) or {}
            # One-engine records carry the handoff fields at top
            # level; older records nest them under story_verdict.
            handoff = None
            if isinstance(sv, dict):
                handoff = sv.get("story_verdict") or (
                    sv if sv.get("market") else None)
            inner = rec.get("candidates") if isinstance(rec, dict) else None
            if not handoff or not inner:
                continue
            cands = []
            for c in inner:
                market, outcome = _label_market(c.get("label"))
                score = c.get("score") or {}
                cands.append({
                    "label": c.get("label"), "market": market,
                    "outcome": outcome, "odds": c.get("odds"),
                    "edge": score.get("value_edge", c.get("edge")),
                    "raw_prob": c.get("raw_prob"),
                    "eligible": bool(c.get("eligible")),
                    "confidence": score.get("conf"),
                    "raw_edge": (round((c["raw"] - c["imp"]) * 100.0, 2)
                                 if c.get("raw") is not None
                                 and c.get("imp") is not None else None),
                    "ref": c})
            try:
                d = gs.decide_pick(cands, handoff)
            except Exception as exc:
                out[eid] = {"error": "%s: %s" % (type(exc).__name__, exc)}
                continue
            pick = d.get("pick")
            sim = {"story_applied": bool(d.get("story_applied")),
                   "no_bet_reason_code": d.get("no_bet_reason_code"),
                   "pick": None}
            if pick:
                sim["pick"] = {"label": pick.get("label"),
                               "market": pick.get("market"),
                               "outcome": pick.get("outcome"),
                               "odds": pick.get("odds"),
                               "calibrated_edge": pick.get("edge"),
                               "confidence": pick.get("confidence"),
                               "raw_edge": pick.get("raw_edge")}
                passed, reasons = gate_story_pick({
                    "confidence": pick.get("confidence"),
                    "raw_edge": pick.get("raw_edge"),
                    "calibrated_edge": pick.get("edge")})
                sim["gate_pass"] = passed
                sim["gate_reasons"] = reasons
            out[eid] = sim
    finally:
        for f, val in saved.items():
            if val is None:
                os.environ.pop(f, None)
            else:
                os.environ[f] = val
    return out


def _load_verdicts(path):
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    vs = doc.get("verdicts") if isinstance(doc, dict) else doc
    return vs if isinstance(vs, list) else []


def run(run_dir, out_dir=None):
    """Fail-open: missing inputs log a note, never raise to caller
    beyond returning the note (shadow must not block the board)."""
    out_dir = out_dir or run_dir
    early_path = os.path.join(run_dir, "early_verdicts.json")
    story_path = None
    for cand in (os.path.join(run_dir, "early_story",
                              "story_verdicts.json"),
                 os.path.join(run_dir, "story_verdicts.json")):
        if os.path.exists(cand):
            story_path = cand
            break
    if not os.path.exists(early_path) or story_path is None:
        return {"record_only": True, "status": "inputs_missing",
                "early": os.path.exists(early_path),
                "story": story_path}
    early = _load_verdicts(early_path)
    story_by_id = {v["eventId"]: v for v in _load_verdicts(story_path)
                   if isinstance(v, dict) and v.get("eventId")}
    rows = shadow_rows(early, story_by_id)
    cand_path = os.path.join(run_dir, "early_candidates.json")
    if os.path.exists(cand_path):
        try:
            with open(cand_path, encoding="utf-8") as f:
                sims = simulate_binding(json.load(f), story_by_id)
        except Exception:
            sims = {}
        for r in rows:
            sim = sims.get(r["eventId"])
            r["simulated_binding"] = sim
            pick = (sim or {}).get("pick")
            r["simulated_would_swap"] = bool(
                pick and sim.get("gate_pass")
                and not (pick["market"] == r["early_pick"]["market"]
                         and pick["outcome"] == r["early_pick"]["outcome"]))
    summary = summarise(rows)
    sims = [r.get("simulated_binding") or {} for r in rows]
    summary["simulated_fixtures"] = sum(1 for x in sims if x)
    summary["simulated_gate_pass"] = sum(
        1 for x in sims if x.get("gate_pass"))
    summary["simulated_would_swap"] = sum(
        1 for r in rows if r.get("simulated_would_swap"))
    vals = sorted((x.get("pick") or {}).get("calibrated_edge")
                  for x in sims if (x.get("pick") or {}).get(
                      "calibrated_edge") is not None)
    summary["simulated_edge_median"] = (
        round(statistics.median(vals), 2) if vals else None)
    summary["status"] = "ok"
    summary["story_source"] = os.path.relpath(story_path, run_dir)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "early_story_shadow.jsonl"),
              "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    with open(os.path.join(out_dir, "early_story_shadow_summary.json"),
              "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=1)
    return summary


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("usage: early_story_shadow.py <run_dir> [out_dir]")
        return 2
    try:
        summary = run(argv[0], argv[1] if len(argv) > 1 else None)
    except Exception as exc:  # shadow never blocks the board
        print(json.dumps({"record_only": True, "status": "error",
                          "error": "%s: %s" % (type(exc).__name__, exc)}))
        return 0
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
