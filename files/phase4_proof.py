"""Phase 4 proof: re-derive the price-blind ranking + adopted slip
list on real boards.

Re-runs the Phase 4 logic over the recorded 9 and 10 December 2026
boards and checks the plan's proof bar (section 6) as adopted by
Peter on 10 Dec 2026 19:50 WAT (the 13-slip list: calibrated edge
for top-N slips, story conviction for odds-target slips). Read-only:
it never writes into a run folder.

Usage (from files/):
  python3 phase4_proof.py <run-dir> [<run-dir> ...]
  e.g. python3 phase4_proof.py \\
           ~/workspace/daily-runs/2026-12-09 \\
           ~/workspace/daily-runs/2026-12-10

  python3 phase4_proof.py --dump-off <file> <run-dir> [...]
      also writes the flag-OFF re-derived slip leg sets (one
      eventId list per slip per day) to <file> as JSON. Run it once
      with the new code and once with the base (pre-Phase 4) code
      and diff the two files: identical dumps are the proof that
      the flag-OFF board is byte-identical.

What it checks (each item PASS / FAIL / SKIP with the reason):
  R1  ranking: the sharp price does not move the order. The board
      is built flag ON twice, with two adversarial close sets
      (one favouring the home side everywhere, one disfavouring
      it, so the sharp edge flips sign on most legs); the leg sets
      must be identical. A second, structural check: the adopted
      ordering key is in the config -- top-N slips rank by
      calibrated edge ("edge"), odds-target slips by story
      conviction, three_odds keeps its own construction.
  R2  no-cap: no family quota and no line cap. A synthetic board
      whose top 10 are all one family builds a 10-leg Defensible
      10 of that family, and a Lottery ticket holding one line at
      100% share. The config carries no family-quota / line-cap
      keys (the lottery ticket's own quota:true is the adopted
      exact-40 quota, not a family quota).
  R3  top-40: the re-derived Lottery ticket holds exactly 40 legs
      when 40 eligible legs exist (and ships short with a reason
      when fewer), and every slip holds one leg per fixture.
  R4  sharp-price: the Pinnacle close is recorded on every leg and
      never used to pick. Flag ON with the run's closes (9 Dec: an
      empty sharp_closing.json; 10 Dec: no file at all) records the
      honest gap on every leg; available records carry the fair
      odds beside the raw closing odds; the picks are identical
      with and without closes; "sharp_edge" is locked out of
      VALID_RANK_KEYS.
  S1  Top 5 builds 5 / ships short, never pads (SKIP while the
      Top 5 slip is not in the config -- worker B).
  S2  Opp-1 dedup stays (re-affirmed 11 Dec 2026, D-21): a
      10-leg board's Lottery ticket keeps the 10 legs and the
      identical Defensible 10 is emptied as its duplicate.
  S3  1000-odds cap note reads 40 (build.cap and max_legs 40).
  S4  Overnight has no n=6 (uncapped: no n, or n >= the 40-leg
      pipeline ceiling).
  S5  "Daily Top 40" appears nowhere as a product name.
  S6  Top 20 is not built as a slip.

Workers A (ranking) and B (slip list) build in parallel, so some
items depend on their pieces: an item whose input is absent is
SKIP (not checkable yet); an item that runs and does not meet the
bar is FAIL, with the owning worker named in the reason. The
coordinator runs the full proof at integration.

Exit 0 only when every checkable item passes; exit 1 otherwise.
"""
import copy
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import sharp_edge
import slip_builder

FLAG_ENV = "GOAT_PHASE4_PRICE_BLIND_RANKING"
ARNETT_ID = "sr:match:74695564"

TOP_N_SLUGS = ("lottery_ticket", "twenty_thousand_odds",
               "defensible_10", "match_result_10", "halves_10",
               "corners_10", "xg_10", "nonsenior", "overnight")
ODDS_TARGET_SLUGS = ("hundred_odds", "thousand_odds")

# Two valid fair trios (implied probabilities sum to 1.0): one
# favouring Home (p 0.60/0.25/0.15), one disfavouring it
# (p 0.30/0.30/0.40). A Home leg at 2.44 has sharp edge +46% under
# the first and -27% under the second -- the sharp price flips sign
# on most legs, so any ranking that read it would move.
TRIO_FAVOUR_HOME = {"Home": 1.67, "Draw": 4.00, "Away": 6.67}
TRIO_DISFAVOUR_HOME = {"Home": 3.33, "Draw": 3.33, "Away": 2.50}


def _load(path):
    with open(path) as f:
        return json.load(f)


def _set_flag(on):
    if on:
        os.environ[FLAG_ENV] = "1"
    else:
        os.environ.pop(FLAG_ENV, None)


GAP_REASON = getattr(
    slip_builder, "SHARP_GAP_REASON",
    "Pinnacle close unavailable -- December quota exhausted")
# getattr fallback so this script also runs on base (pre-Phase 4) code
# for the --dump-off comparison: base has no SHARP_GAP_REASON, and the
# R4a check then fails there (expected) while the dump is still
# written.


def _phase4_on():
    """The flag as slip_builder reads it (worker A's helper wins
    when landed, else this env var -- the Phase 3 pattern)."""
    try:
        from goat_scoring import phase4_price_blind_ranking
        return bool(phase4_price_blind_ranking())
    except (ImportError, AttributeError):
        return os.environ.get(FLAG_ENV, "").strip().lower() in (
            "1", "true", "yes")


def _close_from_trio(trio):
    return {"odds": dict(trio), "fair_odds": dict(trio),
            "bookmaker": "pinnacle", "provider": "oddspapi",
            "quality": "KICKOFF_PROXY",
            "source": "oddspapi:pinnacle:history"}


def _adversarial_closes(verdicts, trio):
    return {v["eventId"]: _close_from_trio(trio)
            for v in verdicts if isinstance(v, dict)
            and v.get("eventId")}


def _load_run_closes(run_dir):
    """(closes_or_None, note): the run's sharp_closing.json, or
    None when the file is absent (10 Dec) -- never a live call."""
    path = os.path.join(run_dir, "sharp_closing.json")
    if not os.path.exists(path):
        return None, "no sharp_closing.json on disk"
    doc = _load(path)
    if not isinstance(doc, dict):
        return {}, "sharp_closing.json is not an object (%d closes)" % 0
    return doc, "%d closes on disk" % len(doc)


def _build(verdicts_doc, events, closes, flag_on):
    """Slips from the recorded verdicts (deep-copied: the build
    annotates them in place). Mirrors build_report's call."""
    _set_flag(flag_on)
    try:
        return slip_builder.build_slips(
            copy.deepcopy(verdicts_doc["verdicts"]), verdicts_doc,
            slip_builder.load_config(), events=events,
            exclude_event_ids={ARNETT_ID}, sharp_closes=closes)
    finally:
        _set_flag(False)


def _slip_legs(built):
    return {name: [v["eventId"] for v in info["legs"]]
            for name, info in built.items()}


def _make_verdict(i, combined=60.0):
    gv = {
        "action": "KEEP",
        "agreement": {"agree": True, "distance_pts": 1.0,
                      "evidence": "synthetic", "story_pick": None},
        "evidence_audit": {"verdict": "SUPPORTED", "delta_pts": 0.5,
                           "evidence": "synthetic", "flags": [],
                           "recomputed_prob": 40.0},
        "reason": "synthetic",
    }
    return {
        "eventId": "S%02d" % i,
        "home": "Home %d" % i, "away": "Away %d" % i,
        "league": "Test League", "level": "Senior",
        "kickoff_wat": "2026-12-03 12:00:00+01:00",
        "verdict": "SELECTION", "market": "1X2",
        "market_id": "1", "specifier": "",
        "outcome": "Home", "odds": 2.44,
        "raw_prob": 40.0, "combined_score": combined,
        "confidence": 65.0, "value_edge": 5.0,
        "score_breakdown": {"edge": 5.0},
        "thin_data": False, "early_pass_done": False,
        "pivoted": False, "original_under_market": None,
        "goal_verifier": gv,
    }


class _Results:
    def __init__(self):
        self.items = []  # (id, status, reason)

    def check(self, item_id, status, reason):
        self.items.append((item_id, status, reason))

    @property
    def ok(self):
        return all(s != "FAIL" for _, s, _ in self.items)


def _check_r1_ranking(results, verdicts_doc, events):
    # R1a: adversarial closes must not move the order.
    verdicts = verdicts_doc["verdicts"]
    fav = _build(verdicts_doc, events,
                 _adversarial_closes(verdicts, TRIO_FAVOUR_HOME), True)
    dis = _build(verdicts_doc, events,
                 _adversarial_closes(verdicts, TRIO_DISFAVOUR_HOME),
                 True)
    if _slip_legs(fav) == _slip_legs(dis):
        results.check("R1a", "PASS",
                      "flag-ON builds identical under two adversarial "
                      "close sets (sharp edge flips sign, picks do not "
                      "move)")
    else:
        diff = [n for n in fav if _slip_legs(fav)[n] != _slip_legs(dis)[n]]
        results.check("R1a", "FAIL",
                      "picks move with the sharp price in slips: %s"
                      % ", ".join(diff))


def _check_r1b_ordering_key(results):
    # R1b: the adopted ordering key is in the config.
    cfg = slip_builder.load_config()
    cats = {c["name"]: c for c in cfg.get("categories") or []}
    wrong_top = [n for n in TOP_N_SLUGS
                 if n in cats and cats[n].get("rank_key") != "edge"]
    missing_top = [n for n in TOP_N_SLUGS if n not in cats]
    wrong_odds = [n for n in ODDS_TARGET_SLUGS
                  if n in cats
                  and cats[n].get("rank_key") != "story_conviction"]
    three = cats.get("three_odds", {})
    if not wrong_top and not wrong_odds and not missing_top \
            and three.get("rank_key") == "calibrated_p":
        results.check("R1b", "PASS",
                      "top-N slips rank by calibrated edge, odds-target "
                      "slips by story conviction, three_odds by "
                      "calibrated_p")
    else:
        results.check("R1b", "FAIL",
                      "adopted ordering key not in config (top-N not "
                      "on edge: %s; odds-target not on story_conviction: "
                      "%s; top-N missing: %s; three_odds rank: %s) -- "
                      "workers A/B" % (wrong_top or "none",
                                       wrong_odds or "none",
                                       missing_top or "none",
                                       three.get("rank_key")))


def _check_r2_no_cap(results):
    # R2a: one family may take the whole of a top-N slip, and one
    # line may take the whole of a slip -- no quota, no line cap.
    vs = [_make_verdict(i, combined=100.0 - 8.0 * i)
          for i in range(1, 13)]
    _set_flag(True)
    try:
        built = slip_builder.build_slips(
            copy.deepcopy(vs), None, slip_builder.load_config(),
            regen_time="2026-12-03 08:00:00+01:00")
    finally:
        _set_flag(False)
    def10 = built.get("defensible_10", {}).get("legs") or []
    lot = built.get("lottery_ticket", {}).get("legs") or []
    if len(def10) == 10 and all(v.get("market") == "1X2"
                               for v in def10):
        results.check("R2a", "PASS",
                      "Defensible 10 holds 10/10 legs of one family "
                      "(no family quota)")
    else:
        results.check("R2a", "FAIL",
                      "Defensible 10 holds %d legs, not 10 of one "
                      "family -- a quota may be enforced" % len(def10))
    if len(lot) == 12 and len({v["eventId"] for v in lot}) == 12:
        results.check("R2b", "PASS",
                      "Lottery ticket holds all 12 eligible legs on "
                      "one line (no line cap)")
    else:
        results.check("R2b", "FAIL",
                      "Lottery ticket holds %d legs, not all 12 -- a "
                      "line cap may be enforced" % len(lot))
    # R2c: the config carries no family-quota / line-cap keys.
    cfg = slip_builder.load_config()
    bad = []
    for cat in cfg.get("categories") or []:
        build = cat.get("build") or {}
        for key in ("family_quota", "line_cap", "family_cap"):
            if key in build:
                bad.append("%s.%s" % (cat["name"], key))
        if "quota" in build and cat["name"] != "lottery_ticket":
            bad.append("%s.quota" % cat["name"])
    if not bad:
        results.check("R2c", "PASS",
                      "no family-quota / line-cap keys in the config "
                      "(lottery_ticket quota:true is the adopted "
                      "exact-40 quota)")
    else:
        results.check("R2c", "FAIL",
                      "quota/cap keys present: %s" % ", ".join(bad))


def _check_r3_top40(results, built):
    lot = built.get("lottery_ticket") or {}
    legs = lot.get("legs") or []
    qualified = lot.get("qualified")
    one_per = all(len({v["eventId"] for v in info["legs"]})
                  == len(info["legs"])
                  for info in built.values())
    if not one_per:
        dups = [n for n, info in built.items()
                if len({v["eventId"] for v in info["legs"]})
                != len(info["legs"])]
        results.check("R3b", "FAIL",
                      "a fixture appears twice in one slip: %s"
                      % ", ".join(dups))
    else:
        results.check("R3b", "PASS",
                      "one leg per fixture in every slip")
    if qualified is None:
        results.check("R3a", "SKIP",
                      "lottery_ticket carries no qualified count")
    elif len(legs) == min(40, qualified):
        if len(legs) == 40:
            results.check("R3a", "PASS",
                          "Lottery ticket holds exactly 40 legs "
                          "(%d eligible)" % qualified)
        elif lot.get("shortfall"):
            results.check("R3a", "PASS",
                          "Lottery ticket ships short with a reason "
                          "(%d of 40, %d eligible)"
                          % (len(legs), qualified))
        else:
            results.check("R3a", "FAIL",
                          "Lottery ticket holds %d of 40 with no "
                          "shortfall reason" % len(legs))
    else:
        results.check("R3a", "FAIL",
                      "Lottery ticket holds %d legs with %d eligible "
                      "(expected %d)" % (len(legs), qualified,
                                         min(40, qualified)))


def _check_r4_sharp(results, run_dir, verdicts_doc, events, built_on):
    closes, note = _load_run_closes(run_dir)
    legs = [v for s in built_on.values() for v in s["legs"]]
    if not legs:
        results.check("R4a", "SKIP", "no legs built -- nothing to check")
        results.check("R4b", "SKIP", "no legs built -- nothing to check")
        return
    missing = [v for v in legs if "sharp_edge" not in v]
    if missing:
        results.check("R4a", "FAIL",
                      "%d/%d built legs carry no sharp_edge record "
                      "(%s)" % (len(missing), len(legs), note))
    else:
        avail = [v for v in legs
                 if v["sharp_edge"].get("sharp_edge") == "available"]
        gaps = [v for v in legs
                if v["sharp_edge"].get("sharp_edge") == "not_available"]
        bad_gap = [v for v in gaps
                   if v["sharp_edge"].get("reason") is None
                   or v["sharp_edge"].get("fair_odds") is not None
                   or v["sharp_edge"].get("sharp_edge_linear") is not None]
        bad_avail = [v for v in avail
                     if v["sharp_edge"].get("fair_odds") is None
                     or v["sharp_edge"].get("closing_odds") is None]
        if closes is None or len(closes) == 0:
            if len(avail) == 0 and not bad_gap and all(
                    v["sharp_edge"].get("reason")
                    == GAP_REASON for v in gaps):
                results.check("R4a", "PASS",
                              "%d/%d legs record the honest gap "
                              "(%s; %s)" % (len(gaps), len(legs),
                                            GAP_REASON,
                                            note))
            else:
                results.check("R4a", "FAIL",
                              "gap not recorded honestly: %d available, "
                              "%d bad gap records (%s)"
                              % (len(avail), len(bad_gap), note))
        else:
            if not bad_avail and not bad_gap:
                results.check("R4a", "PASS",
                              "%d/%d legs carry the sharp reference "
                              "(fair + raw close), %d honest gaps (%s)"
                              % (len(avail), len(legs), len(gaps), note))
            else:
                results.check("R4a", "FAIL",
                              "%d available records lack fair/raw close, "
                              "%d bad gap records (%s)"
                              % (len(bad_avail), len(bad_gap), note))
    # R4b: the picks are identical with and without the run's closes.
    without = _build(verdicts_doc, events, None, True)
    if _slip_legs(built_on) == _slip_legs(without):
        results.check("R4b", "PASS",
                      "picks identical with and without the run's "
                      "closes (%s)" % note)
    else:
        diff = [n for n in built_on
                if _slip_legs(built_on)[n] != _slip_legs(without)[n]]
        results.check("R4b", "FAIL",
                      "picks move with the run's closes in slips: %s"
                      % ", ".join(diff))


def _check_r4_lockout(results):
    if "sharp_edge" in slip_builder.VALID_RANK_KEYS:
        results.check("R4c", "FAIL",
                      "sharp_edge is a valid rank key")
        return
    cfg = slip_builder.load_config()
    pools = (cfg.get("global") or {}).get("pools") or {}
    if not pools:
        results.check("R4c", "SKIP", "config carries no pools to test")
        return
    import json as _json
    bad_cfg = copy.deepcopy(cfg)
    bad_cfg["global"]["pools"][next(iter(pools))]["rank_key"] = \
        "sharp_edge"
    with tempfile.NamedTemporaryFile("w", suffix=".json",
                                    delete=False) as f:
        _json.dump(bad_cfg, f)
        tmp = f.name
    try:
        slip_builder.load_config(tmp)
    except slip_builder.SlipConfigError:
        results.check("R4c", "PASS",
                      "sharp_edge locked out of VALID_RANK_KEYS; a "
                      "config naming it fails validation")
    except Exception as exc:  # noqa: BLE001 - any other error is a fail
        results.check("R4c", "FAIL",
                      "config naming sharp_edge raised %s, not "
                      "SlipConfigError" % type(exc).__name__)
    else:
        results.check("R4c", "FAIL",
                      "config naming sharp_edge loads without error")
    finally:
        os.remove(tmp)


def _check_slip_list(results):
    cfg = slip_builder.load_config()
    cats = {c["name"]: c for c in cfg.get("categories") or []}
    approved = list(cfg.get("approved_slips") or [])
    # S1: Top 5 builds 5 / ships short, never pads.
    if "top_5" not in cats and "top_5" not in approved:
        results.check("S1", "SKIP",
                      "Top 5 slip not in the config -- worker B piece "
                      "not integrated")
    else:
        cat = cats.get("top_5") or {}
        build = cat.get("build") or {}
        vs = [_make_verdict(i, combined=100.0 - 8.0 * i)
              for i in range(1, 13)]
        _set_flag(True)
        try:
            built = slip_builder.build_slips(
                copy.deepcopy(vs), None, cfg,
                regen_time="2026-12-03 08:00:00+01:00")
        finally:
            _set_flag(False)
        top5 = built.get("top_5") or {}
        legs = top5.get("legs") or []
        qualified = top5.get("qualified")
        if len(legs) == 5:
            results.check("S1", "PASS", "Top 5 builds exactly 5 legs")
        elif qualified is not None and len(legs) == min(5, qualified) \
                and top5.get("shortfall"):
            results.check("S1", "PASS",
                          "Top 5 ships short with a reason (%d of 5)"
                          % len(legs))
        else:
            results.check("S1", "FAIL",
                          "Top 5 holds %d legs (qualified %s, "
                          "shortfall %r) -- worker B"
                          % (len(legs), qualified,
                             top5.get("shortfall")))
    # S2: Opp-1 dedup stays (re-affirmed 11 Dec 2026, D-21) -- a
    # 10-leg board's Lottery ticket and Defensible 10 would hold
    # the same 10 legs; the later duplicate is emptied with a
    # recorded reason so no duplicate code can be minted.
    vs = [_make_verdict(i, combined=100.0 - 8.0 * i)
          for i in range(1, 11)]
    _set_flag(True)
    try:
        built = slip_builder.build_slips(
            copy.deepcopy(vs), None, slip_builder.load_config(),
            regen_time="2026-12-03 08:00:00+01:00")
    finally:
        _set_flag(False)
    lot = (built.get("lottery_ticket") or {}).get("legs") or []
    def10_slip = built.get("defensible_10") or {}
    def10 = def10_slip.get("legs") or []
    if len(lot) == 10 and def10 == [] and \
            def10_slip.get("duplicate_of") == "lottery_ticket":
        results.check("S2", "PASS",
                      "Lottery ticket keeps the 10 legs; identical "
                      "Defensible 10 emptied as its duplicate "
                      "(Opp-1 dedup, D-21)")
    else:
        results.check("S2", "FAIL",
                      "identical leg sets not deduped "
                      "(lottery %d legs, defensible %d legs, "
                      "duplicate_of %r) -- "
                      "apply_exact_duplicate_dedup must run flag ON"
                      % (len(lot), len(def10),
                         def10_slip.get("duplicate_of")))
    # S3: 1000-odds cap note reads 40.
    thou = cats.get("thousand_odds") or {}
    build = thou.get("build") or {}
    note = thou.get("note") or ""
    if build.get("cap") == 40 and thou.get("max_legs") == 40 \
            and "Hard cap 40" in note and "25 legs" not in note:
        results.check("S3", "PASS",
                      "thousand_odds cap 40 (build.cap, max_legs, "
                      "note all read 40)")
    else:
        results.check("S3", "FAIL",
                      "thousand_odds cap is not 40 everywhere "
                      "(build.cap=%r, max_legs=%r, note names 25: %s) "
                      "-- worker B"
                      % (build.get("cap"), thou.get("max_legs"),
                         "25 legs" in note))
    # S4: Overnight has no n=6.
    over = cats.get("overnight") or {}
    obuild = over.get("build") or {}
    n = obuild.get("n")
    if n is None or n >= 40:
        results.check("S4", "PASS",
                      "Overnight uncapped (build.n=%r)" % (n,))
    else:
        results.check("S4", "FAIL",
                      "Overnight still capped at n=%r -- worker B"
                      % (n,))
    # S5: "Daily Top 40" appears nowhere as a product name.
    hits = []
    for path in ("slips_config.json", "slip_builder.py",
                 "build_report.py"):
        full = os.path.join(HERE, path)
        if not os.path.exists(full):
            continue
        with open(full, encoding="utf-8") as f:
            text = f.read()
        if "daily top 40" in text.lower():
            hits.append(path)
    if not hits:
        results.check("S5", "PASS",
                      "'Daily Top 40' appears nowhere as a product "
                      "name (config + builder + report)")
    else:
        results.check("S5", "FAIL",
                      "'Daily Top 40' still appears in: %s"
                      % ", ".join(hits))
    # S6: Top 20 is not built as a slip.
    if "top_20" in approved or "top_20" in cats:
        results.check("S6", "FAIL",
                      "top_20 is an approved slip/category")
    else:
        results.check("S6", "PASS",
                      "Top 20 is not built as a slip (board list only)")


def _day_report(run_dir, results):
    name = os.path.basename(run_dir.rstrip("/"))
    verdicts_doc = _load(os.path.join(run_dir, "verdicts.json"))
    events_doc = _load(os.path.join(run_dir, "events.json"))
    events = events_doc if isinstance(events_doc, list) \
        else list(events_doc.values())
    closes, note = _load_run_closes(run_dir)
    built_on = _build(verdicts_doc, events, closes, True)
    _check_r1_ranking(results, verdicts_doc, events)
    _check_r3_top40(results, built_on)
    _check_r4_sharp(results, run_dir, verdicts_doc, events, built_on)
    off_dump = {n: [v["eventId"] for v in info["legs"]]
                for n, info in
                _build(verdicts_doc, events, None, False).items()}
    return off_dump, len(verdicts_doc["verdicts"])


def main(argv):
    args = list(argv[1:])
    dump_off = None
    if "--dump-off" in args:
        i = args.index("--dump-off")
        dump_off = args[i + 1]
        del args[i:i + 2]
    if len(args) < 1:
        print(__doc__)
        return 2
    results = _Results()
    dumps = {}
    # Config / synthetic checks run once (they do not depend on the
    # run folder); per-day checks run inside _day_report.
    _check_r1b_ordering_key(results)
    _check_r2_no_cap(results)
    _check_r4_lockout(results)
    _check_slip_list(results)
    for run_dir in args:
        name = os.path.basename(run_dir.rstrip("/"))
        try:
            off_dump, n = _day_report(run_dir, results)
        except FileNotFoundError as exc:
            results.check("RUN-" + name, "SKIP",
                          "run folder unreadable: %s" % (exc,))
            continue
        dumps[name] = off_dump
        print("== %s == (%d verdicts)" % (run_dir, n))
    for item_id, status, reason in results.items:
        print("%-4s %s: %s" % (status, item_id, reason))
    if dump_off:
        with open(dump_off, "w") as f:
            json.dump(dumps, f, indent=1, sort_keys=True)
        print("flag-OFF dump written: %s" % dump_off)
    n_pass = sum(1 for _, s, _ in results.items if s == "PASS")
    n_fail = sum(1 for _, s, _ in results.items if s == "FAIL")
    n_skip = sum(1 for _, s, _ in results.items if s == "SKIP")
    print("\n== TOTALS == PASS=%d FAIL=%d SKIP=%d" % (n_pass, n_fail,
                                                     n_skip))
    print("PROOF: %s" % ("PASS" if results.ok else "FAIL"))
    return 0 if results.ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
