#!/usr/bin/env python3
"""Merge the 6 main analysis batch files + early verdicts for 5 Dec 2026.

Reads analysis_results/batch_1..6.json ({"batch": N, "verdicts": [...]}) and
early_verdicts.json (6 already-booked overnight verdicts). Writes verdicts.json
({"date","run","generated_at_utc","verdicts": [...184...]}) sorted by kickoff,
plus merge_main_report.json. Exit 1 on any validation problem (fix the batch
file, do not book). Derives market_family from evaluated_families when the
batch omitted the top-level field. Recomputes combined_score from the
breakdown and corrects it when it differs by >0.5.

NE6 (GOAT Neural Engine): after assembly, the board is normalised through
the canonical live module goat_merge (fixes 2/5/6/7/9/12/15 — one
margin-removed implied_prob / value_edge definition, corners citations,
pivot audit fields + gate, Win Either Half fields, phantom drop, best-pick
scores, proxy-priced note, negative-EV labels). See goat_merge.py.
"""
import itertools
import json, os, re, sys
from datetime import datetime, timezone
import board_generation

# NE6 promotion: the merge normalisation lives in the canonical live
# module goat_merge (~/workspace/goals/daily-oracle-report-pipeline/files/
# goat_merge.py once landed).
# INTEGRATION: the integrated tree root (parent of run-folder/) is
# tried first; post-landing that dir is the run folder, which holds no
# goat_merge.py, so the check falls through to the live pipeline dir.
# (m3, review 2 Dec 2026: the NE6 staging-dir fallback is removed — a
# staging path must not be baked into a landing file.)
for _p in (os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
           "/home/hatch/workspace/goals/daily-oracle-report-pipeline/files"):
    if os.path.exists(os.path.join(_p, "goat_merge.py")):
        sys.path.insert(0, _p)
        break
from goat_merge import (MergeValidationError, apply_d42_exclusion,  # noqa: E402
                        d42_exclusion_code, d42_exclusion_on,
                        enrichment_by_id, events_by_id, load_json,
                        normalise_board)
# Story at merge time (Option A, 8 Dec 2026): the story functions are
# imported tolerantly — they are additive, not load-bearing. A
# goat_merge predating Option A (e.g. the live dir while the worktree
# merge_main is staged) runs the merge with the story unavailable
# (counted in the report, never a merge failure). The core merge
# functions above stay hard imports: without them there is no merge.
try:
    from goat_merge import (apply_story_at_merge,  # noqa: E402
                            load_batch_candidates, load_story_verdicts,
                            propagate_odds_check,
                            propagate_story_data)
    try:
        from goat_merge import propagate_preview_record  # noqa: E402
    except ImportError:
        propagate_preview_record = None
except ImportError:
    apply_story_at_merge = None
    load_batch_candidates = None
    load_story_verdicts = None
    propagate_odds_check = None
    propagate_story_data = None
    propagate_preview_record = None
# Story at merge time (Option A, 8 Dec 2026): decide_pick /
# final_story_flags are injected into goat_merge.apply_story_at_merge
# (goat_merge stays stdlib-only). Same NE13 path order as the batch
# drivers: the script's own dir first, live pipeline dir as fallback.
# A failed import is a counted no-op for the story (the board still
# merges) — never a merge failure.
try:
    sys.path.insert(0, "/home/hatch/workspace/goals/daily-oracle-report-pipeline/files")
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import goat_scoring as gs  # noqa: E402
    _decide_pick, _final_story_flags = gs.decide_pick, gs.final_story_flags
except Exception as _gs_err:  # noqa: BLE001
    _decide_pick, _final_story_flags = None, None
    print("WARNING: goat_scoring unavailable (%s) — story not applied" % _gs_err)

# RUN may be overridden for tests / future runs:
#   GOAT_RUN_DIR=/path/to/run python3 merge_main.py
RUN = os.environ.get("GOAT_RUN_DIR",
                     "/home/hatch/workspace/daily-runs/2026-12-06")
# Family taxonomy: NO local list here (6 Dec 2026, taxonomy ruling).
# The single source of truth is goat_merge.WHITELIST_FAMILIES;
# the merge-time gate lives in goat_merge.normalise_board
# (market_family whitelist + evaluated_families unknown-key
# check), which runs over every verdict below. A second list
# here drifted — it accepted the retired keys excluded_goals /
# halves_double_chance and rejected the canonical
# second_half_goals — so it is deleted, not synced.
# F-332: single source of truth in no_bet_codes.py (the literal copy
# here missed board_gate's "coherence_gate", F-326).
from no_bet_codes import NO_BET_CODES as PERMITTED_NB_CODES  # noqa: E402
from market_register import is_gg_no, is_under_direction as _shared_is_under_direction  # noqa: E402
REQUIRED = ["eventId", "home", "away", "league", "kickoff_wat", "verdict",
            "market", "specifier", "outcome", "odds", "confidence",
            "implied_prob", "value_edge", "edge_basis", "rationale",
            "bookAs", "flag_for_oddsportal", "evaluated_families",
            "score_breakdown", "combined_score", "p_win", "p_draw",
            "pivoted", "thin_data", "previews_found", "level",
            "market_family"]

def is_under_direction(v):
    fam = v.get('market_family') or ''
    out = v.get('outcome') or ''
    mkt = v.get('market') or ''
    if fam in ('corners', 'cards_shots_fouls_offsides'):
        return False
    # One fence, one home: market_register.is_under_direction.
    # The local copy read family both_halves plus outcome Yes as
    # banned, which banned the allowed Both Halves Over Yes and
    # missed the banned Both Halves Over No; its Goal Bounds arm
    # also caught the lawful 0-3 range. Corners and cards count
    # markets keep their exemption above: the ban is goals
    # Under and GG-No.
    return _shared_is_under_direction(mkt, out, fam)

def run_live_measurement_sidecars(run_dir, date):
    """Run live measurement records that used to have no caller.

    Corners coverage, corners pressure and acceleration call counts
    now run on every main merge. They write records beside the board
    and change no pick, rank, slip or booking. Each failure is named
    in the returned report, because a measurement fault must not
    block delivery and must not disappear silently either.
    """
    report = {}
    for name, module_name in (
            ("corners_coverage", "corners_coverage_shadow"),
            ("corners_pressure", "corners_pressure_shadow")):
        try:
            module = __import__(module_name)
            code = module.main(
                ["--run-dir", run_dir, "--date", date])
            report[name] = {"status": "ok" if code == 0 else "failed",
                            "exit_code": code}
        except Exception as exc:  # noqa: BLE001 - named, never silent
            report[name] = {"status": "error",
                            "error": "%s: %s"
                            % (type(exc).__name__, exc)}
    try:
        import accel_shadow
        report["accel"] = {
            "status": "ok",
            "measurement": accel_shadow.shadow(run_dir),
        }
        with open(os.path.join(run_dir, "accel_measurement.json"),
                  "w", encoding="utf-8") as handle:
            json.dump(report["accel"]["measurement"], handle,
                      indent=1, sort_keys=True)
    except Exception as exc:  # noqa: BLE001 - named, never silent
        report["accel"] = {"status": "error",
                           "error": "%s: %s"
                           % (type(exc).__name__, exc)}
    return report


def main():
    problems, corrections = [], []
    want = []
    for i in range(1, 7):
        b = json.load(open(os.path.join(RUN, 'analysis_batches', f'batch_{i}.json')))
        want.extend(b['eventIds'])
    verdicts, seen = [], set()
    for i in range(1, 7):
        p = os.path.join(RUN, 'analysis_results', f'batch_{i}.json')
        if not os.path.exists(p):
            problems.append(f'MISSING batch file: {p}')
            continue
        part = json.load(open(p))
        vs = part['verdicts'] if isinstance(part, dict) else part
        for v in vs:
            eid = v.get('eventId')
            if eid in seen:
                problems.append(f'duplicate eventId {eid} (batch {i})')
            seen.add(eid)
            verdicts.append(v)
    missing = [e for e in want if e not in seen]
    extra = [e for e in seen if e not in set(want)]
    if missing:
        problems.append(f'missing fixtures: {len(missing)} {missing[:10]}')
    if extra:
        problems.append(f'extra fixtures not in universe: {len(extra)} {extra[:10]}')

    # Story at merge time (Option A, Week 2 fix, 8 Dec 2026): the story
    # selector runs at cron step 5b (Amendment A1), BEFORE the step-6
    # batch analysis and BEFORE this merge — so story_verdicts.json
    # already exists when the batches call decide_pick, and this
    # application settles the FINAL pick: it runs here, once, over
    # each fixture's persisted candidates + story verdict, BEFORE the
    # REQUIRED-field loop below, so the loop validates the final pick
    # (combined recompute, Under check, specifier check,
    # DNB p_win/p_draw presence). (The "story runs AFTER the batches"
    # note this replaces predates A1: on the 8 Dec board the story
    # file did not exist at batch time. The live order since A1 is
    # story -> batches -> merge.)
    # Phase 2 (story-first, GOAT_PHASE2_STORY_FIRST, 10 Dec 2026):
    # this step is the BINDING final pick — the story pick binds
    # (see goat_merge.apply_story_at_merge: the 5-point cap is gone
    # and the corners abstention is gone); a board pick that already
    # IS the story pick is a no-op consistency check, never a
    # double-apply. Early verdicts are appended after this point and
    # are never touched (already booked overnight).
    # A missing story file or missing candidates files is a counted
    # fail-open no-op, never a merge failure. The events map is loaded
    # here for market-id lookup on a swap (the canonical load for
    # normalise_board below reads the file again).
    if apply_story_at_merge is None:
        # goat_merge predates Option A: the merge proceeds without
        # the story (see the tolerant import above).
        story_by_eid, story_status = {}, "unavailable"
        story_report = {"status": "goat_merge_story_unavailable",
                        "story_status": story_status, "counts": {}}
        corrections.append(('story', 'goat_merge has no story functions',
                            'story not applied — merge predates Option A'))
    else:
        _ev = {}
        _ev_path = os.path.join(RUN, 'events.json')
        if os.path.exists(_ev_path):
            _ev = events_by_id(load_json(_ev_path))
        story_by_eid, story_status = load_story_verdicts(
            os.path.join(RUN, 'story_verdicts.json'))
        candidates_by_batch = {}
        for _n in range(1, 7):
            _cands, _cstatus = load_batch_candidates(
                os.path.join(RUN, 'analysis_results'), _n)
            candidates_by_batch[_n] = _cands
            if _cstatus != 'ok':
                corrections.append(('story', 'batch_%d_candidates.json %s' % (_n, _cstatus),
                                    'candidates unavailable — picks stand'))
        try:
            story_report = apply_story_at_merge(
                verdicts, story_by_eid, candidates_by_batch,
                events_by_id=_ev, decide_pick=_decide_pick,
                final_story_flags=_final_story_flags, story_status=story_status)
        except Exception as e:  # noqa: BLE001
            # A malformed candidates/model record (e.g. a string-valued
            # model triple, which passes the _num() guards elsewhere
            # but raises in round()) must never fail the whole merge:
            # the story application is additive, the published picks
            # stand, and the failure is counted. Missing files are
            # already fail-open inside apply_story_at_merge; this
            # covers the malformed-record case the loaders cannot.
            story_report = {"status": "story_apply_failed",
                            "story_status": story_status, "counts": {},
                            "error": "%s" % e}
            corrections.append(('story', 'apply_story_at_merge failed (%s)' % e,
                                'story not applied — picks stand'))
            print("WARNING: story application failed (%s) — picks stand" % e)
        print("story: status=%s story_first=%s story_verdicts=%d swaps=%d binds=%d "
              "agrees=%d too_far=%d ineligible=%d "
              "not_a_candidate=%d g2_blocked=%d no_story=%d no_candidates=%d pre_mismatch=%d"
              % (story_report['status'],
                 story_report.get('story_first',
                                  os.environ.get(
                                      "GOAT_PHASE2_STORY_FIRST", ""
                                      ).strip().lower() in (
                                          "1", "true", "yes")),
                 len(story_by_eid),
                 story_report['counts'].get('swaps', 0),
                 story_report['counts'].get('story_first_binds', 0),
                 story_report['counts'].get('story_agrees_with_board', 0),
                 story_report['counts'].get('story_too_far', 0),
                 story_report['counts'].get('story_ineligible', 0),
                 story_report['counts'].get('story_not_a_candidate', 0),
                 story_report['counts'].get('g2_blocked', 0),
                 story_report['counts'].get('no_story_verdict', 0),
                 story_report['counts'].get('no_candidates', 0),
                 story_report['counts'].get('pre_mismatch', 0)))


    # D-42 hard gate (15 Dec 2026 audit Phase 1): non-senior thin
    # exclusion, always on, env cannot disable. Runs here, after
    # the story binding settles the final pick and before the
    # REQUIRED-field loop, so converted No-bet verdicts are validated
    # as No-bets. Early verdicts are appended after this point and are
    # never touched (already booked overnight). story_by_eid is {} when
    # the story file is unavailable — has_story then defaults True
    # (fail-open: the no-story arm cannot fire on a pipeline outage).
    if d42_exclusion_on():
        _d42_n = 0
        for _v in verdicts:
            _has_story = (True if story_status == "unavailable"
                          else _v.get("eventId") in story_by_eid)
            _code = d42_exclusion_code(_v, _has_story)
            if _code:
                _pick = "%s %s @%s" % (_v.get("market") or "",
                                       _v.get("outcome") or "",
                                       _v.get("odds") or "")
                apply_d42_exclusion(_v, _code)
                corrections.append((_v.get("eventId"),
                                    "D-42 excluded (%s)" % _code, _pick))
                _d42_n += 1
        print("D-42 hard gate: %d fixture(s) excluded" % _d42_n)

    for v in verdicts:
        eid = v.get('eventId')
        for k in REQUIRED:
            # market_family may be present-but-null (batches write null on
            # NO_BETs); treat null like missing so derivation can fire.
            if k not in v or (k == 'market_family' and v.get(k) is None):
                # market_family derivable from evaluated_families; level derivable from league
                if k == 'market_family':
                    sel = [f for f, d in (v.get('evaluated_families') or {}).items()
                           if isinstance(d, dict) and d.get('selected')]
                    if len(sel) == 1:
                        v['market_family'] = sel[0]
                        corrections.append((eid, 'market_family derived', sel[0]))
                    elif v.get('verdict') == 'NO_BET':
                        # NO_BETs have no selected market by definition; a
                        # null family is the expected shape, not a defect.
                        pass
                    else:
                        problems.append(f'{eid}: market_family missing, cannot derive (selected={sel})')
                elif k == 'level':
                    # F-227: team-name-aware -- a U21 team name counts
                    # when the league name carries no age marker.
                    lg = (v.get('league') or '').lower()
                    _text = " ".join([v.get('league') or '', v.get('home') or '',
                                      v.get('away') or '']).lower()
                    _age = re.search(r"\bu-?(1[5-9]|2[0-3])\b", _text)
                    v['level'] = (('U' + _age.group(1)) if _age
                                  else 'Youth' if re.search(r"\b(juvenil|juvenile|youth|junior|academy)\b", lg)
                                  else "Women's" if ('women' in lg or "women's" in lg) else 'Senior')
                    corrections.append((eid, 'level derived', v['level']))
                else:
                    problems.append(f'{eid}: missing required field {k}')
        # NO_BET verdicts carry no selected market; a null family is the
        # expected shape (batches write market_family: null explicitly).
        # Family validity is gated by goat_merge.normalise_board
        # below (the single whitelist), not by a local list here.
        if v.get('verdict') == 'SELECTION':
            bd = v.get('score_breakdown') or {}
            try:
                # F-212 (5 Dec 2026): C1 weights — 0.40 Edge / 0.20
                # Confidence (Peter-approved); the old 0.30/0.30 Rule 22
                # weights are superseded (cf. validate_board.py R22).
                # Phase 7 (10 Dec 2026): the weights come from the
                # single home (goat_scoring.combined_weights) —
                # LowVar 0.15 with the flag OFF, 0.00 with it ON.
                # Never a local copy: a hardcoded copy here would
                # "correct" a flag-ON board back to flag-OFF weights.
                # Defensive getattr: in the staged worktree layout
                # this module resolves goat_merge/goat_scoring from
                # the LIVE dir (see the path loop above), whose
                # pre-Phase-7 goat_scoring has no combined_weights —
                # fall back to the pre-Phase-7 weights there (the
                # live module's own truth). In the live layout
                # post-sync both resolve to the new files.
                _gs = globals().get("gs")
                _w = getattr(_gs, "combined_weights", None) \
                    if _gs is not None else None
                if _w is not None:
                    w_e, w_c, w_d, w_l, w_n = _w()
                else:  # goat_scoring unavailable or pre-Phase-7.
                    w_e, w_c, w_d, w_l, w_n = 0.40, 0.20, 0.15, 0.15, 0.10
                recomputed = (w_e * float(bd.get('edge', 0)) + w_c * float(bd.get('confidence', 0))
                              + w_d * float(bd.get('data', 0)) + w_l * float(bd.get('lowvar', 0))
                              + w_n * float(bd.get('news', 0)))
            except Exception:
                problems.append(f'{eid}: score_breakdown not numeric: {bd}')
                continue
            old = v.get('combined_score')
            if old is None or abs(float(old) - recomputed) > 0.5:
                corrections.append((eid, 'combined_score', f'{old} -> {round(recomputed, 2)}'))
                v['combined_score'] = round(recomputed, 2)
            for k, val in bd.items():
                if val is None or not (0 <= float(val) <= 100):
                    problems.append(f'{eid}: score component {k}={val} out of range')
            if v.get('specifier') is None:
                problems.append(f'{eid}: specifier is null (must be present; "" if line-free)')
            if is_under_direction(v):  # rule 17 HARD, P0 live included
                problems.append(f"{eid}: UNDER-direction selection {v.get('market')} {v.get('outcome')!r} — rule 17")
            if v.get('pivoted') and not v.get('original_under_market'):
                problems.append(f'{eid}: pivoted=true but no original_under_market')
            fam = v.get('market_family')
            if fam in ('totals', 'asian_totals', 'team_totals', 'corners'):
                if not re.search(r'\d', v.get('outcome') or ''):
                    problems.append(f"{eid}: outcome desc lacks a line: {v.get('market')} {v.get('outcome')!r}")
            if fam in ('draw_no_bet', 'double_chance'):
                if v.get('p_win') is None or v.get('p_draw') is None:
                    problems.append(f'{eid}: DNB/DC verdict missing structured p_win/p_draw')
            if fam == 'halves' and 'Win Either Half' in (v.get('market') or ''):
                for k in ('p_win_h1', 'p_win_h2', 'p_win_match'):
                    if v.get(k) is None:
                        problems.append(f'{eid}: Win Either Half verdict missing {k}')
            if v.get('raw_prob') is not None and not v.get('pivoted') and float(v['raw_prob']) < 65:
                # Rule 19: legitimate as a verdict (rule 21 — every fixture
                # gets its best market), but it must NEVER appear in a slip.
                # Recorded here, not a merge failure; both slip builders
                # filter these legs out of every category.
                corrections.append((eid, 'slip_excluded raw_prob<65 non-pivot',
                                    v['raw_prob']))
        elif v.get('verdict') == 'NO_BET':
            code = v.get('no_bet_reason_code')
            if code not in PERMITTED_NB_CODES:
                problems.append(f"{eid}: NO_BET without valid no_bet_reason_code: {code!r}")
        else:
            problems.append(f"{eid}: unknown verdict {v.get('verdict')!r}")

    srl = [v for v in verdicts if 'srl' in (v.get('league') or '').lower()
           or (v.get('home') or '').endswith('Srl') or (v.get('away') or '').endswith('Srl')]
    if srl:
        problems.append(f"SRL fixtures present: {[v['eventId'] for v in srl]}")

    # Early verdicts: already booked overnight fixtures, appended as-is.
    # A missing file means the early pass produced no verdicts (the
    # early fixture then sits in the main batches, as on 30 Dec 2026);
    # name that as an empty early set instead of crashing the merge.
    _early_path = os.path.join(RUN, 'early_verdicts.json')
    if os.path.exists(_early_path):
        early = json.load(open(_early_path))['verdicts']
    else:
        early = []
        corrections.append(('early', 'early_verdicts.json absent, '
                            'named empty early set', 0))
    for v in early:
        v['early_pass_done'] = True
        if 'level' not in v:
            # F-227: team-name-aware -- a U21 team name counts when the
            # league name carries no age marker.
            lg = (v.get('league') or '').lower()
            _text = " ".join([v.get('league') or '', v.get('home') or '',
                              v.get('away') or '']).lower()
            _age = re.search(r"\bu-?(1[5-9]|2[0-3])\b", _text)
            v['level'] = (('U' + _age.group(1)) if _age
                          else 'Youth' if re.search(r"\b(juvenil|juvenile|youth|junior|academy)\b", lg)
                          else "Women's" if ('women' in lg or "women's" in lg) else 'Senior')
            corrections.append((v['eventId'], 'level derived (early)', v['level']))
        if v['eventId'] in seen:
            problems.append(f"early eventId already in main batches: {v['eventId']}")
        seen.add(v['eventId'])
        verdicts.append(v)

    # D-63: early verdicts were appended after apply_story_at_merge,
    # so propagate their story odds_check here (merge-owned). R27
    # then fails closed on any shipped early pick whose story price
    # was never verified against the book.
    if propagate_odds_check is not None:
        _oc_counts = propagate_odds_check(
            [v for v in verdicts if v.get('early_pass_done')],
            locals().get('story_by_eid') or {})
        corrections.append(('odds_check_early', 'propagated',
                            _oc_counts))
    # Same append point, same reason: early verdicts carry the
    # fixture preview record too (rule 16), not the batch zero.
    if propagate_preview_record is not None:
        _pv_counts = propagate_preview_record(
            [v for v in verdicts if v.get('early_pass_done')],
            locals().get('story_by_eid') or {})
        corrections.append(('preview_record_early', 'propagated',
                            _pv_counts))

    # NE6: canonical merge normalisation (adjudication fixes 2/5/6/7/9/12/15).
    # Runs over the full board (main batches + early verdicts). Correctable
    # definition violations are fixed in place and logged in corrections;
    # unverifiable ones land in problems, which fail the run below
    # (exit 1) — never silently. See goat_merge.py for the definitions.
    events = {}
    ev_path = os.path.join(RUN, 'events.json')
    if os.path.exists(ev_path):
        events = events_by_id(load_json(ev_path))
    else:
        problems.append('events.json missing — implied_prob cannot be '
                        'margin-removed (fix 2 unverifiable)')

    # D-67 early-pass story gap (Phase 2, flag ON —
    # GOAT_PHASE2_STORY_FIRST): an early-pass verdict whose event or
    # story record is missing must never ship as a complete, unflagged
    # SELECTION. The verdict still ships — withholding every early
    # verdict would break the overnight board — but the gap is named
    # here, on the verdict and in the merge report, so no gap ever
    # passes as complete again. (The build-side half of this fix
    # lives in build_early_analysis.py: attach-at-build-time plus a
    # completeness check; this is the ship-side half, which catches
    # verdicts built before the fix or by any other path.)
    if os.environ.get("GOAT_PHASE2_STORY_FIRST", "").strip().lower() in (
            "1", "true", "yes"):
        # NB: the loop variable must not be `_ev` — that name holds
        # the events map loaded for apply_story_at_merge above, and
        # rebinding it here left p0_live holding the last verdict
        # instead of the events map (devig records silently missing
        # whenever this flag was on; fixed 14 Dec 2026).
        for _early_v in verdicts:
            if not _early_v.get('early_pass_done'):
                continue
            _eid = _early_v.get('eventId')
            _gaps = []
            if _eid not in events:
                _gaps.append('missing event record')
            if story_status != 'unavailable' and _eid not in story_by_eid:
                _gaps.append('no story record')
            if _gaps:
                _early_v['early_gap'] = '; '.join(_gaps)
                # Also on the verdict's visible flags list, so the gap
                # is named wherever flags are shown (board, audit) and
                # not only in the merge report.
                _fl = _early_v.get('flags')
                if not isinstance(_fl, list):
                    _fl = []
                    _early_v['flags'] = _fl
                for _g in _gaps:
                    if _g not in _fl:
                        _fl.append(_g)
                corrections.append((_eid,
                                    'early-pass verdict %s' % '; '.join(_gaps),
                                    '%s v %s' % (_early_v.get('home') or '',
                                                 _early_v.get('away') or '')))
    enrichment = {}
    en_path = os.path.join(RUN, 'enrichment_v2.json')
    if os.path.exists(en_path):
        enrichment = enrichment_by_id(load_json(en_path))
    nrep = normalise_board(verdicts, events, enrichment, strict=False)
    problems.extend(nrep['problems'])
    corrections.extend(nrep['corrections'])
    for _v in verdicts:
        if _v.get('flag_for_review'):
            corrections.append((_v.get('eventId'), 'flagged for review',
                                '; '.join(_v.get('flag_reasons') or [])))

    # Phase 6 (story-first rebuild, 10 Dec 2026) — LLM check (Q5 layer 2).
    # Advisory only, flag-gated (GOAT_PHASE6_LLM_CHECK, default OFF):
    # flag OFF = run_llm_checks returns immediately and the verdicts
    # are byte-identical. Flag ON with no advisor registered = every
    # short-listed pick records "LLM check did not run". The real
    # advisor is NOT wired here — see files/llm_check.py and
    # docs/phase6-llm-check-design.md. The step runs here, after the
    # final pick is settled and before verdicts.json is written, so
    # the record persists on the verdict and build_report can render
    # it. Fail-open like the story application above: the check must
    # never fail the merge — an exception is counted, picks stand.
    # Only the exception TYPE is recorded, never its message (which
    # could carry a credential).
    # Advisor: Muse Spark via Muse tokens ($0), file bridge,
    # only when GOAT_PHASE6_ADVISOR=filebridge; priced pool wired
    # from batch candidates so a modify can be taken on engine
    # numbers only. Flag stays OFF until trial + Peter flip.
    try:
        from llm_check import run_llm_checks  # noqa: E402
        from llm_advisor import (make_advisor_from_env,  # noqa: E402
                                 priced_pool_from_candidates)
        run_llm_checks(
            verdicts, story_verdicts=locals().get("story_by_eid"),
            advisor=make_advisor_from_env(),
            candidates_by_event=priced_pool_from_candidates(
                locals().get("candidates_by_batch") or {}))
        # Phase 6 shadow week (Peter 11 Dec 2026): record-only.
        from llm_advisor import run_shadow, shadow_enabled
        from llm_check import phase6_llm_check as _p6_on
        if shadow_enabled() and not _p6_on():
            _sh = run_shadow(
                verdicts, make_advisor_from_env(),
                priced_pool_from_candidates(
                    locals().get("candidates_by_batch") or {}),
                os.path.join(RUN, "phase6_shadow.jsonl"),
                run_date=os.path.basename(os.path.normpath(RUN)))
            print("phase6 shadow record-only: %s" % _sh["rows"])
    except Exception as _llm_e:  # noqa: BLE001
        print("WARNING: LLM check step failed (%s) — picks stand"
              % type(_llm_e).__name__)
        corrections.append(("llm_check",
                            "LLM check step failed (%s)"
                            % type(_llm_e).__name__,
                            "picks stand"))

    # Batch A board gate (11 Dec 2026, F-310): confidence floor with
    # story-aligned fall-through, story-agreement, raw-edge sanity cap,
    # negative-edge hard gate, written no-bet reasons with buckets,
    # reserve reclassification, reason reconciliation. Runs last, on the
    # settled picks, before verdicts.json is written. A gate failure is
    # a merge problem (fail closed): a board the gate could not judge
    # must not ship ungated.
    # Batch C (F-330): story data + odds_check on every verdict
    # before the gate, so divergence/thin/stale-odds can gate.
    try:
        if propagate_story_data is not None:
            _sd = propagate_story_data(
                verdicts, locals().get('story_by_eid') or {},
                events_by_id=events, enrichment_by_id=enrichment)
            corrections.append(('story_data', 'propagated', _sd))
        if propagate_odds_check is not None:
            _oc = propagate_odds_check(
                verdicts, locals().get('story_by_eid') or {})
            corrections.append(('odds_check_all', 'propagated', _oc))
        if propagate_preview_record is not None:
            _pv = propagate_preview_record(
                verdicts, locals().get('story_by_eid') or {})
            corrections.append(('preview_record_all', 'propagated',
                                _pv))
    except Exception as _sd_e:  # noqa: BLE001
        problems.append("story data propagation failed (%s) — "
                        "data-honesty gate cannot judge, do not book"
                        % type(_sd_e).__name__)
    board_gate_report = {"counts": {}, "longshot_watch": [],
                         "quarantined": []}
    try:
        from board_gate import apply_board_gate  # noqa: E402
        _cands_by_id = {}
        for _batch in (locals().get("candidates_by_batch") or {}).values():
            if isinstance(_batch, dict):
                _cands_by_id.update(_batch)
        board_gate_report = apply_board_gate(
            verdicts, _cands_by_id,
            events_by_id=events or locals().get("_ev") or {})
        corrections.append(('board_gate', 'Batch A gate applied',
                            board_gate_report["counts"]))
        print("board_gate: %s buckets=%s"
              % (board_gate_report["counts"],
                 board_gate_report.get("buckets")))
    except Exception as _bg_e:  # noqa: BLE001
        problems.append("board_gate failed (%s: %s) — board not gated, "
                        "do not book" % (type(_bg_e).__name__, _bg_e))

    # P0 LIVE (14 Dec 2026) + doctrine amendment (same day audit):
    # story-first selection -- argmax only within story-aligned
    # markets, never-Under pivot to a supported story-aligned
    # non-handicap landing first (rule 17 preserved)
    # + Shin/power live devig + harm monitor + claims
    # table + bundle ledger commit. Runs LAST, after board_gate.
    # p0 relabels gate_labels. GOAT_P0_LIVE=0 reverts to the story
    # path; GOAT_DOCTRINE_STORY_FIRST=0 reverts to global argmax.
    # Failure here is loud:
    # a half-live board must not ship silently.
    import p0_live as _p0
    _date = os.path.basename(os.path.normpath(RUN))
    _cand = _p0.load_candidates(RUN)
    # Pass the canonical events map loaded above for normalise_board
    # (`events`), never the story step's `_ev`: `_ev` only exists when
    # apply_story_at_merge is available and was once clobbered by the
    # D-67 loop, silently starving p0_live's devig of event records.
    _p0_rep, _shadow_rows, _devig_recs = _p0.apply_global_argmax(
        verdicts, _cand, events, _date)
    _p0_rep["harm_monitor"] = _p0.harm_report(RUN)
    _p0_rep["claims_table"] = _p0.claims_table()
    if _p0_rep["live"]:
        _p0_rep["bundle_ledger"] = _p0.bundle_commit(verdicts, _date, RUN)
    for _name, _rows in (("shadow_books.jsonl", _shadow_rows),
                         ("devig_live.jsonl", _devig_recs)):
        with open(os.path.join(RUN, _name), "w") as _f:
            for _r in _rows:
                _f.write(json.dumps(_r, sort_keys=True) + "\n")
    with open(os.path.join(RUN, "p0_live_report.json"), "w") as _f:
        json.dump(_p0_rep, _f, indent=1, sort_keys=True, default=str)
    corrections.append(('p0_live', 'doctrine story-first live selection (non-Under)',
                        {k: _p0_rep[k] for k in ("live", "swapped", "under_live",
                         "devig_repriced", "story_exact_rate")}))
    print("p0_live: live=%s swapped=%d under=%d devig=%d exact=%.3f"
          % (_p0_rep["live"], _p0_rep["swapped"], _p0_rep["under_live"],
             _p0_rep["devig_repriced"], _p0_rep["story_exact_rate"]))

    # Probability coherence repair after the last pick change.
    # Normalise ran before board gate and p0 argmax, and p0
    # swaps plus de-vig repricing move market, odds and implied
    # chance after that normalise. Repair every main selection
    # here, before audit live stamps ranking inputs and before
    # Arbiter reads the cards, so calibrated chance, push
    # chance, expected value and lower bound describe the
    # shipped pick in one basis. Early pass rows are already
    # booked and stay untouched. A repair failure is a merge
    # problem, never a silent stale board.
    try:
        try:
            from goat_merge import (
                repair_probability_coherence_after_pick_change)
        except ImportError:
            # Staged merge_main beside an older goat_merge:
            # repair through coherence_gate directly, the
            # same definition the helper calls.
            import coherence_gate as _coherence_gate

            def repair_probability_coherence_after_pick_change(
                    rows):
                repaired = 0
                for row in rows or []:
                    if not isinstance(row, dict) \
                            or row.get("verdict") != "SELECTION" \
                            or row.get("early_pass_done"):
                        continue
                    _coherence_gate.normalise(row)
                    if isinstance(row.get("c_hat"), (int, float)):
                        repaired += 1
                return repaired
        _coherence_repaired = \
            repair_probability_coherence_after_pick_change(verdicts)
        corrections.append((
            'probability_coherence',
            'repaired after last pick change',
            _coherence_repaired))
        print("probability_coherence: repaired=%d"
              % _coherence_repaired)
    except Exception as _coherence_e:  # noqa: BLE001 fail closed
        problems.append(
            "probability coherence repair failed (%s) - "
            "board probability fields unproven, do not book"
            % type(_coherence_e).__name__)

    # Audit shadow->live (14 Dec 2026, owner order): lower-bound
    # ranking input, weights scores, calibration ladder rung/identity,
    # xG-fallback bucket + widened sd, news delta, ledger chain
    # verification -- stamped on the shipped picks after p0_live
    # settles them, consumed by the ranked lists below, slip ranking
    # and the board. Picks/odds/confidence unchanged; fitted
    # calibration, w_hat blend, corners and APWin stay gated.
    # Kill switch GOAT_AUDIT_LIVE=0 (+ per-item switches). A broken
    # ledger chain is a problem: do not book on a tampered ledger.
    _audit_rep = {}
    try:
        import audit_live_wiring as _alw
        _audit_rep = _alw.apply_live(verdicts, _cand, RUN, _date)
        corrections.append(('audit_live',
                            'shadow slices wired live (LB ranking, '
                            'calibration ladder, xG bucket, ledger '
                            'verify)', {
                                k: _audit_rep.get(k) for k in
                                ("selections", "lower_bound",
                                 "xg_buckets", "calibration_rungs",
                                 "ledger", "killed")}))
        print("audit_live: selections=%s lb=%s ledger=%s"
              % (_audit_rep.get("selections"),
                 _audit_rep.get("lower_bound"),
                 (_audit_rep.get("ledger") or {}).get("status")))
        if (_audit_rep.get("ledger") or {}).get("status") == "broken":
            problems.append(
                "bundle ledger chain broken (%s) — do not book"
                % "; ".join(_audit_rep["ledger"].get("problems") or []))
    except Exception as _al_e:  # noqa: BLE001 - ranking input, not a gate
        print("WARNING: audit live wiring failed (%s) - board stands "
              "on combined-score ranking" % type(_al_e).__name__)
        corrections.append(('audit_live', 'FAILED (%s) - board stands'
                            % type(_al_e).__name__, None))

    # P1/P3 shadows (14 Dec 2026): record-only sidecars (NB corners, DC
    # scoreline, LB/weights rankings, calibration sample sizes, P3
    # diagnostics). Fail-open: a shadow error is logged, never blocks
    # the board. Kill switch GOAT_P1_SHADOW_WIRING=0. Corners flag OFF,
    # never-Under untouched (shadow picks exclude Under-direction).
    try:
        import p1_shadow_wiring as _p1w
        _p1_rep = _p1w.run_p1_shadows(
            RUN, verdicts, _cand, events,
            locals().get('story_by_eid') or {}, _date)
        corrections.append(('p1_shadows', 'record-only sidecars written',
                            {k: v.get('fixtures_recorded')
                             for k, v in _p1_rep['slices'].items()
                             if isinstance(v, dict)}))
        print("p1_shadows: slices=%s errors=%s"
              % (sorted(_p1_rep['slices']), _p1_rep['errors'] or 'none'))
    except Exception as _p1_e:  # noqa: BLE001 - shadow never blocks delivery
        print("WARNING: p1 shadow wiring failed (%s) - board stands"
              % type(_p1_e).__name__)

    # News ablation shadow (14 Dec 2026, issue #296): record-only
    # sidecar news_ablation_shadow.json in the run folder — picks,
    # ranks and top-20 membership with the news component neutralised,
    # evidence for a later news-weight decision. Runs here, after
    # p0_live settled the shipped picks, so the record describes the
    # board that actually ships. Fail-open: run_shadow never raises
    # and never mutates verdicts; the wrap covers an import failure
    # too. A shadow error is logged, never blocks delivery. Kill
    # switch GOAT_NEWS_ABLATION_SHADOW=0.
    # First stamp weights + scored candidates into the verdicts
    # (14 Dec 2026): without them the first wired run measured rank
    # changes on fallback weights with candidates_scored=0 on every
    # row, so pick_changed was vacuous. Stamping is record-only (no
    # pick/score field touched) and persists into verdicts.json, so
    # a later CLI re-run measures the same real pick change. Its own
    # wrap: a stamp failure still lets the shadow run, unstamped.
    try:
        import news_ablation as _na
        _stamp_rep = _na.stamp_verdicts(verdicts, _cand)
        corrections.append(('news_ablation_stamp',
                            'weights + scored candidates stamped '
                            'into verdicts (record-only)',
                            _stamp_rep))
        print("news_ablation_stamp: verdicts=%d weights=%d "
              "unproven=%d candidates=%d fixtures=%d errors=%d"
              % (_stamp_rep["verdicts"], _stamp_rep["weights_stamped"],
                 _stamp_rep["weights_unproven"],
                 _stamp_rep["candidates_total"],
                 _stamp_rep["candidates_stamped"],
                 _stamp_rep["errors"]))
    except Exception as _stamp_e:  # noqa: BLE001 - never blocks delivery
        print("WARNING: news ablation stamp failed (%s) - "
              "board stands" % type(_stamp_e).__name__)
    try:
        import news_ablation as _na
        _na_rep = _na.run_shadow(RUN, verdicts)
        if not _na_rep.get("enabled"):
            print("news_ablation_shadow: disabled "
                  "(GOAT_NEWS_ABLATION_SHADOW)")
        elif _na_rep.get("error"):
            print("WARNING: news ablation shadow failed (%s) - "
                  "board stands" % _na_rep["error"])
            corrections.append(('news_ablation_shadow',
                                'shadow failed (%s)' % _na_rep["error"],
                                'board stands'))
        else:
            corrections.append(('news_ablation_shadow',
                                'record-only sidecar written',
                                {k: _na_rep[k] for k in (
                                    "selections_scored",
                                    "selections_skipped", "rank_changed",
                                    "topn_changed", "pick_changed")}))
            print("news_ablation_shadow: scored=%d skipped=%d "
                  "rank_changed=%d topn_changed=%d pick_changed=%d"
                  % (_na_rep["selections_scored"],
                     _na_rep["selections_skipped"],
                     _na_rep["rank_changed"], _na_rep["topn_changed"],
                     _na_rep["pick_changed"]))
    except Exception as _na_e:  # noqa: BLE001 - shadow never blocks delivery
        print("WARNING: news ablation shadow wiring failed (%s) - "
              "board stands" % type(_na_e).__name__)

    # Family track stamp: the booking guard can only enforce what the
    # board carries. Flags default live when no flags file exists.
    # A disabled family is quarantined and named as a problem, because
    # it needs a re-pick and must never ship silently.
    try:
        import shadow as _family_shadow
        _flags = _family_shadow.load_flags(os.path.join(RUN, 'flags.json'))
        verdicts, _flag_actions = _family_shadow.apply_flags_to_board(
            verdicts, _flags)
        _disabled = [a for a in _flag_actions
                     if a.get('action', '').startswith('disabled')]
        corrections.append(('family_flags', 'track stamped on verdicts',
                            {'actions': len(_flag_actions),
                             'disabled': len(_disabled)}))
        if _disabled:
            problems.append(
                'disabled family selections need re-pick: %s'
                % [a.get('eventId') for a in _disabled])
    except Exception as _flag_e:  # noqa: BLE001 - fail closed below
        problems.append('family flag stamping failed (%s) - do not book'
                        % type(_flag_e).__name__)

    verdicts.sort(key=lambda v: v.get('kickoff_wat') or '')
    sels = [v for v in verdicts if v.get('verdict') == 'SELECTION']
    nbs = [v for v in verdicts if v.get('verdict') != 'SELECTION']
    data_voids = [v for v in nbs if v.get('no_bet_reason_code') == 'data_void']
    if len(data_voids) > 2:
        problems.append(f'{len(data_voids)} data-void no-bets (max 2): {[v["eventId"] for v in data_voids]}')

    # Date comes from the run folder (GOAT_RUN_DIR), never a hardcoded value.
    run_date = os.path.basename(os.path.normpath(RUN))
    # CP-19: carry the fixture universe the merge was given, so the
    # board coverage audit can prove every fixture was accounted for
    # instead of reporting universe-not-supplied. Batch assignment
    # ids first, then the early overnight verdicts, deduplicated in
    # order. A fixture with no verdict stays listed, so the audit
    # names it missing rather than the board looking complete.
    _universe = list(dict.fromkeys(
        list(want) + [v.get('eventId') for v in early
                      if v.get('eventId')]))
    out = {"date": run_date, "run": "main",
           "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
           "fixture_universe_event_ids": _universe,
           "verdicts": verdicts,
           # Batch A (F-310): labelled, never slip legs (their verdicts
           # are NO_BET); quarantined maths errors stay visible.
           "longshot_watch": board_gate_report.get("longshot_watch", []),
           "quarantined": board_gate_report.get("quarantined", [])}
    try:
        from data_honesty import board_rates as _board_rates
        out["board_rates"] = _board_rates(verdicts)
    except Exception:
        out["board_rates"] = None
    out["audit_live"] = _audit_rep or None
    # Ranked slip lists for build_report.py / book_main_slips.py (combined
    # score; longshot cap: implied_prob < 30 can never anchor a slip).
    main_sels = [v for v in sels if not v.get('early_pass_done')]
    def rank_key(v):
        # Audit live (14 Dec 2026): lower-bound EV is a ranking input
        # via live_rank_score (combined + 10*clip(lb_ev)); shrunk
        # weights score breaks ties. Kill switch GOAT_AUDIT_LIVE=0 /
        # GOAT_AUDIT_LB_RANKING=0 leaves live_rank_score absent and
        # this falls back to the combined-score order exactly.
        _live = v.get('live_rank_score')
        return (-(_live if _live is not None
                  else (v.get('combined_score') or 0)),
                -(v.get('weights_shrunk_score') or 0),
                -(v.get('raw_prob') or 0),
                v.get('kickoff_wat') or '')
    ranked = sorted(main_sels, key=rank_key)
    anchorable = [v for v in ranked if (v.get('implied_prob') or 0) >= 30]
    out["strongest_5"] = [v['eventId'] for v in anchorable[:5]]
    out["top_3_treble"] = [v['eventId'] for v in anchorable[:3]]
    LOWVAR_FAMS = {'totals', 'asian_totals', 'team_totals', 'btts', 'both_halves',
                   'halves', 'goal_bounds', 'result_and_totals', 'to_qualify',
                   'corners', 'cards_shots_fouls_offsides', 'asian_handicap'}
    def is_lowvar(v):
        if v.get('pivoted'):
            return True
        if v.get('market_family') in LOWVAR_FAMS:
            return True
        if v.get('market_family') in ('1x2', 'draw_no_bet') and (v.get('odds') or 99) <= 1.60:
            return True
        return False
    cands = [v for v in anchorable if is_lowvar(v)][:15]
    best_trip, best_diff = None, None
    for trip in itertools.combinations(cands, 3):
        prod = 1.0
        for v in trip:
            prod *= float(v['odds'])
        if best_diff is None or abs(prod - 3.00) < best_diff:
            best_diff, best_trip = abs(prod - 3.00), trip
    out["three_odds_slip"] = [v['eventId'] for v in best_trip] if best_trip else []
    def edge_key(v):
        return (-(v.get('score_breakdown') or {}).get('edge', 0),
                -(v.get('combined_score') or 0), v.get('kickoff_wat') or '')
    by_edge = sorted(main_sels, key=edge_key)
    out["best_value_5"] = [v['eventId'] for v in by_edge[:5]]
    out["value_acca_10"] = [v['eventId'] for v in by_edge[:10]]
    def _edge(v):
        re_ = v.get('raw_edge')
        return re_ if re_ is not None else (v.get('value_edge') or 0)
    out["defensible_10"] = [v['eventId'] for v in ranked
                            if (v.get('confidence') or 0) >= 60 and _edge(v) >= 0][:10]
    out["top_best_20"] = [v['eventId'] for v in ranked[:20]]
    out["forty_best"] = [v['eventId'] for v in ranked[:40]]
    out["generation_id"] = board_generation.begin_generation(
        RUN, run_date=run_date, reason="main merge",
        rotate_if_promoted=True,
        universe_ids=_universe)
    with open(os.path.join(RUN, 'verdicts.json'), 'w') as f:
        json.dump(out, f, indent=2)
    _measurement = run_live_measurement_sidecars(RUN, run_date)
    corrections.append((
        'live_measurement_sidecars',
        'corners coverage, corners pressure and acceleration '
        'records written; no pick changed',
        {name: row.get('status')
         for name, row in _measurement.items()}))
    print("live_measurement_sidecars: %s" % {
        name: row.get('status')
        for name, row in _measurement.items()})
    json.dump({"generation_id": out["generation_id"],
               "problems": problems, "corrections": corrections,
               "ne6": nrep["counts"],
               "story": story_report,
               "board_gate": board_gate_report,
               "counts": {"verdicts": len(verdicts), "selections": len(sels),
                          "no_bets": len(nbs), "pivoted": sum(1 for v in sels if v.get('pivoted')),
                          "thin_data": sum(1 for v in sels if v.get('thin_data')),
                          "flagged_for_review": nrep["flagged"]}},
              open(os.path.join(RUN, 'merge_main_report.json'), 'w'), indent=2)
    print(f"verdicts: {len(verdicts)} ({len(sels)} selections, {len(nbs)} no-bets, "
          f"{sum(1 for v in sels if v.get('pivoted'))} pivoted, "
          f"{sum(1 for v in sels if v.get('thin_data'))} thin-data)")
    print(f"corrections: {len(corrections)}")
    for c in corrections:
        print('  -', c)
    print(f"PROBLEMS: {len(problems)}")
    for p in problems:
        print('  -', p)
    return 0 if not problems else 1

if __name__ == '__main__':
    raise SystemExit(main())
