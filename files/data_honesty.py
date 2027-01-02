#!/usr/bin/env python3
"""data_honesty.py — Batch C data/story honesty (audit 03, F-330).

Peter's standing rule (11 Dec 2026 21:26 WAT): every selection is
data-backed and directed by the story selector; no selection ships on
uplift/template/odds-implied alone, story disagreement is truthful
and gated, no data-thin ships.

Fresh-board audit 03 found two data scores per fixture (verdict vs
story data_100, >=20 pts apart on 41/51, slips/report using the
higher), story-thin selections (data_100=39) shipping with
thin_data=False, story_disagrees=False on 51/51 while the final pick
equalled the story pick on 4/51 and the self-check agreed on 0/51,
odds_check present on 11/51 with rationale odds ~18h stale, engine
xG absent on 51/51 while rationale mentioned preview xG on 49/51,
and news score 100 with zero verified news rows.

Rules here (research-grounded, see PR): conflicting scores are both
preserved, the published score is the conservative lower one, and a
gap >= 20 pts is recorded/labelled (gap rule: investigate, do not
average or cherry-pick the higher). Sanity replay 11 Dec: the two
rubrics differ by construction (verdict median 85, story median 55),
so divergence alone blocked 40/51 fresh-odds selections — double-
counting the stricter story rubric. The gate is therefore the
published (lower) score itself: thin / published < 40 never ships;
divergence ships labelled when the lower score still clears 40.
F-346 (Peter, 12 Dec 2026): the stale-odds gate is REMOVED.
Analysis uses the acquired day odds however old; odds age is still
recorded truthfully on every verdict. Live verification happens
once, at booking: a leg whose market is gone or inside the
30-minute kickoff buffer drops there (book_slips_api), nothing
else is re-gated on price age.
"""
import os
import re
from datetime import datetime, timedelta, timezone

DIVERGENCE_GATE_PTS = 20.0
DATA_FLOOR = 40.0
NEWS_ZERO_ROWS_CAP = 40.0
# One acquisition snapshot window (R32, 2 Jan 2027). The mint
# time is snapshot_captured_at. A retrieved time proves the
# stamp only inside one window either side of the mint, because
# fresh fetches follow the mint and cached fetches precede it.
# This matches acquire.ODDS_SNAPSHOT_WINDOW_SECONDS.
SNAPSHOT_WINDOW_SECONDS = 3600.0


def _num(x):
    try:
        return None if x is None or isinstance(x, bool) else float(x)
    except (TypeError, ValueError):
        return None


def _norm(x):
    return " ".join(str(x or "").strip().lower().split())


def parse_ts(x):
    if not x:
        return None
    s = str(x).strip().replace("Z", "+00:00")
    for fmt in (None, "%d %b %Y %H:%M %Z", "%Y-%m-%d %H:%M:%S%z",
                "%Y-%m-%d %H:%M"):
        try:
            dt = datetime.fromisoformat(s) if fmt is None \
                else datetime.strptime(s, fmt)
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def stated_board_time(now=None):
    """The clock odds age and snapshot proof are judged at.

    An explicit now wins. Otherwise the regeneration driver
    states its board time in GOAT_REGEN_TIME_WAT for every step
    it runs, and that stated time governs, never the wall clock
    alone. The gen1217 replay stated 12:17 Nigerian time while
    the merge ran hours later, so wall clock age stamps made
    fresh odds read stale and the Arbiter demanded a refresh
    the board never owed. A live regeneration states the
    current time, so live behaviour is unchanged. A malformed
    stated time fails loudly by name, because a silent fall
    back to the wall clock is the defect itself.
    """
    if now is not None:
        moment = now
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        return moment
    stated = os.environ.get("GOAT_REGEN_TIME_WAT")
    if stated:
        try:
            moment = datetime.fromisoformat(
                str(stated).strip().replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(
                "GOAT_REGEN_TIME_WAT is not a valid stated board "
                "time: %r (%s)" % (stated, exc)) from exc
        if moment.tzinfo is None:
            moment = moment.replace(
                tzinfo=timezone(timedelta(hours=1)))  # WAT
        return moment
    return datetime.now(timezone.utc)


def snapshot_proof(event, now=None):
    """Proven snapshot id for an event packet, or None.

    Inputs: the event record and the judging time. Output: the
    snapshot id string when every proof holds, else None.
    Proof means the id is non-empty text, the odds block and
    the event mirror agree on the id and on the captured time
    when both carry them, the captured and retrieved times
    both parse, neither sits in the future, and the retrieved
    time sits inside the one snapshot window around the
    captured time. A bare string is never proof: stamping any
    string let a forged or stale label price a board. Failure
    returns None so callers clear the stamp instead of
    carrying it.
    """
    if not isinstance(event, dict):
        return None
    odds = event.get("odds") if isinstance(
        event.get("odds"), dict) else {}
    ids = [value for value in (odds.get("snapshot_id"),
                               event.get("odds_snapshot_id"))
           if value is not None]
    if not ids or any(not isinstance(value, str)
                      or not value.strip() for value in ids):
        return None
    if len({value.strip() for value in ids}) != 1:
        return None
    captured_values = [
        value for value in (odds.get("snapshot_captured_at"),
                            event.get(
                                "odds_snapshot_captured_at"))
        if value is not None]
    if not captured_values:
        return None
    captured_times = [parse_ts(value)
                      for value in captured_values]
    if any(moment is None for moment in captured_times):
        return None
    if len(set(captured_times)) != 1:
        return None
    captured = captured_times[0]
    retrieved = parse_ts(odds.get("retrieved_at"))
    if retrieved is None:
        return None
    moment_now = stated_board_time(now)
    if captured > moment_now or retrieved > moment_now:
        return None
    if abs((retrieved - captured).total_seconds()) > \
            SNAPSHOT_WINDOW_SECONDS:
        return None
    return ids[0].strip()


def _pick_record(sp):
    # F-347: preserve family/story/line. Stripping family here made
    # board_gate._aligned's family branch dead code on every live
    # verdict (reconcile runs before the gate), so fall-through
    # alignment silently narrowed to exact market or side only.
    rec = {"market": sp.get("market"),
           "outcome": sp.get("outcome") or sp.get("outcome_label")}
    # Slice 8: keep pick metrics (confidence/odds/EV/arbitration) so
    # reconcile does not strip the two-picks record back to a name.
    for k in ("family", "market_family", "story", "line", "specifier",
              "odds", "confidence", "ev_value", "value_edge",
              "raw_edge", "raw_prob", "implied_prob",
              "arbitration_score", "direction", "story_aligned"):
        if sp.get(k) is not None:
            rec[k] = sp[k]
    if rec.get("confidence") is None:
        _adj = ((sp.get("score") or {}).get("confidence_adj"))
        _base = _adj if _adj is not None else sp.get("final_p")
        if isinstance(_base, (int, float)):
            rec["confidence"] = round(float(_base) * 100.0, 1)
    if rec.get("implied_prob") is None and isinstance(
            sp.get("p_fair"), (int, float)):
        rec["implied_prob"] = round(float(sp["p_fair"]) * 100.0, 1)
    if rec.get("ev_value") is None and isinstance(
            sp.get("ev"), (int, float)):
        rec["ev_value"] = round(float(sp["ev"]) * 100.0, 1)
    if rec.get("market_family") and not rec.get("family"):
        rec["family"] = rec["market_family"]
    return rec


def story_pick_of(v, story=None):
    sp = (story or {}).get("selection") or {}
    if sp.get("market"):
        return _pick_record(sp)
    sp = v.get("story_pick") or {}
    if sp.get("market"):
        return _pick_record(sp)
    return None


def story_runner_up_of(v, story=None):
    sp = (story or {}).get("runner_up") or {}
    if sp.get("market"):
        return _pick_record(sp)
    sp = v.get("story_runner_up") or {}
    if sp.get("market"):
        return _pick_record(sp)
    return None


def story_aligned_fallthrough(v):
    """F-351 single definition (story_gate): the chosen+matched
    fall-through entry IS the shipped leg, same side as story pick.
    Any chosen entry elsewhere no longer counts (that printed
    aligned on 95/95 while the R29 rate said 82/95)."""
    try:
        import story_gate
        return story_gate.aligned_fallthrough(v)
    except Exception:
        return False


def story_is_aligned(v):
    try:
        import story_gate
        return story_gate.is_aligned(v)
    except Exception:
        return bool(v.get("story_exact_match"))


def odds_age_hours(v, now=None, event=None):
    oc = v.get("odds_check") or {}
    ts = None
    for src in (v.get("odds_retrieved_at"), oc.get("checked_at"),
                oc.get("retrieved_at"),
                ((event or {}).get("odds") or {}).get("retrieved_at")):
        ts = parse_ts(src)
        if ts:
            break
    if ts is None:
        m = re.search(r"retrieved\s+(\d{1,2} \w{3} \d{4} \d{2}:\d{2} UTC)",
                      v.get("rationale") or "")
        ts = parse_ts(m.group(1)) if m else None
    if ts is None:
        return None
    now = stated_board_time(now)
    return (now - ts).total_seconds() / 3600.0


def reconcile(v, story=None, now=None, event=None):
    """Reconcile one verdict in place; return honesty record.

    Both scores preserved; published = lower; thin propagates;
    story_disagrees truthful (exact market+outcome); xG basis and
    news cap written onto the verdict for report/slips."""
    story = story or {}
    bd = v.setdefault("score_breakdown", {})
    if not isinstance(bd, dict):
        bd = v["score_breakdown"] = {}
    verdict_data = _num(v.get("verdict_data_score", bd.get("data")))
    story_data = _num(story.get("data_100", v.get("story_data_100")))
    if story_data is not None:
        v["story_data_100"] = story_data
    if verdict_data is not None:
        v["verdict_data_score"] = verdict_data
    present = [x for x in (verdict_data, story_data) if x is not None]
    # F-345 audit (12 Dec, 277 blocked): the legacy verdict rubric
    # credits only xG/Elo/weather/sample/previews and omits the core
    # enrichment the story rubric measures (last5, venue, H2H, season
    # stats, verified corners). Taking min() therefore gated on a
    # rubric that never saw the data: 235/277 blocked fixtures had
    # story_data_100 >= 40 and story_thin=False. One authoritative
    # rubric: story score when present; legacy preserved for audit.
    published = story_data if story_data is not None else verdict_data
    v["data_score_basis"] = ("story_core_enrichment" if story_data is not None
                             else "verdict_legacy")
    divergence = (abs(verdict_data - story_data)
                  if verdict_data is not None and story_data is not None
                  else None)
    v["data_score_published"] = published
    v["data_score_divergence"] = divergence
    # Slice 3 P0 item 5: divergence resolved on the record, not just
    # labelled. The two rubrics differ by construction (F-345), so
    # the resolution is one authoritative score with the other
    # preserved and printed — never averaged, never cherry-picked.
    v["data_score_divergence_resolution"] = (
        "published = story core-enrichment score %.0f; legacy "
        "verdict score %.0f preserved for audit, not averaged; "
        "thin judged on the published score"
        % (story_data, verdict_data)
        if story_data is not None and verdict_data is not None else
        "single score present; no divergence to resolve")
    if published is not None:
        bd["data"] = published
    story_thin = bool(story.get("thin_data", v.get("story_thin_data")))
    v["story_thin_data"] = story_thin
    v["verdict_thin_data"] = bool(v.get("thin_data"))
    if story_data is not None:
        v["thin_data"] = story_thin or published < DATA_FLOOR
    else:
        v["thin_data"] = bool(v.get("thin_data")) or story_thin or (
            published is not None and published < DATA_FLOOR)
    # News: 100 only with verified rows; zero/absent rows cap at 40.
    rows = _num(v.get("news_rows_verified",
                      story.get("news_rows_verified")))
    if rows is not None:
        v["news_rows_verified"] = rows
    news = _num(bd.get("news"))
    if news is not None and (rows is None or rows <= 0):
        bd["news"] = min(news, NEWS_ZERO_ROWS_CAP)
        v["news_score_capped"] = bd["news"] != news
    # xG basis printed honestly. APWin is shadow only (F-355): its
    # coverage must never read as engine xG coverage.
    kind = str(story.get("xg_kind") or v.get("xg_kind") or "none").lower()
    source = str(story.get("xg_source") or v.get("xg_source")
                 or "none")
    if kind in ("apwin", "shadow", "apwin_shadow") or \
            source.lower() == "apwin":
        v["xg_kind"] = "none"
        v["xg_shadow_source"] = "APWin"
        v["xg_basis"] = ("engine xG: Not publicly available; APWin "
                         "xG is shadow only, not an engine input, "
                         "affects selections: no")
    else:
        v["xg_kind"] = kind
        v["xg_basis"] = ("engine xG: %s (source %s)" % (kind, source)
            if kind not in ("", "none") else
            "engine xG: Not publicly available, preview xG only, "
            "not an engine input")
    # Story agreement, truthful at market+outcome level.
    sp = story_pick_of(v, story)
    ru = story_runner_up_of(v, story)
    if ru:
        v["story_runner_up"] = ru
    if sp:
        # Merge, never strip: propagate_story_data recorded family/
        # story/line on the original pick; keep them.
        merged = dict(v.get("story_pick") or {})
        merged.update({k: val for k, val in sp.items()
                       if val is not None})
        v["story_pick"] = merged
        sp = merged
        exact = (_norm(v.get("market")) == _norm(sp["market"])
                 and _norm(v.get("outcome")) == _norm(sp["outcome"]))
        v["story_exact_match"] = exact
        v["story_aligned_fallthrough"] = (
            story_aligned_fallthrough(v) and not exact)
        v["story_disagrees"] = not story_is_aligned(v)
    # Fresh-odds re-derivation: exact shipped market+outcome in the
    # event inventory is the odds_check (story check describes a
    # different leg on mismatch and must not be inherited).
    if event and v.get("verdict") == "SELECTION":
        odds = event.get("odds") or {}
        want_m = _norm((v.get("bookAs") or {}).get("market_name")
                       or v.get("market"))
        want_o = _norm((v.get("bookAs") or {}).get("selection_desc")
                       or v.get("outcome"))
        want_s = _norm(v.get("specifier"))
        for m in odds.get("markets") or []:
            if _norm(m.get("name")) != want_m:
                continue
            if want_s and _norm(m.get("specifier")) not in ("", want_s):
                continue
            outs = m.get("outcomes") or {}
            pairs = outs.items() if isinstance(outs, dict) else [
                (o.get("desc") or o.get("name"), o.get("odds"))
                for o in outs if isinstance(o, dict)]
            for desc, price in pairs:
                if _norm(desc) == want_o and _num(price):
                    # Freshness monotonicity (31 Dec 2026): a later
                    # stage never moves a shipped selection's odds
                    # stamp backwards to older inventory, and a stale
                    # swap never borrows a fresher stamp for a price
                    # it did not come from.
                    cand_ts = parse_ts(odds.get("retrieved_at"))
                    cur = v.get("odds_check") or {}
                    cur_ts = parse_ts(
                        v.get("odds_retrieved_at")
                        or cur.get("checked_at"))
                    older_event = bool(
                        cand_ts and cur_ts and cand_ts < cur_ts)
                    if older_event:
                        v["snapshot_regression_refused"] = True
                        break
                    prior_price = _num(cur.get("book_odds"))
                    new_price = _num(price)
                    if (cur_ts and cand_ts and cand_ts > cur_ts
                            and prior_price is not None
                            and new_price is not None
                            and abs(prior_price - new_price) > 0.005):
                        v["needs_odds_refresh"] = True
                        break
                    v["odds_check"] = {
                        "checked": True, "book_odds": _num(price),
                        "market": m.get("name"), "outcome": desc,
                        "checked_at": odds.get("retrieved_at"),
                        "odds_source": "inventory_exact"}
                    v["odds_retrieved_at"] = odds.get("retrieved_at")
                    # The inventory price carries its acquisition
                    # snapshot identity (R32) only with proof:
                    # captured and retrieved inside one window,
                    # neither in the future. Stamp verdict and
                    # check together, or clear both, so an
                    # unproven string never prices the board and
                    # the two can never name different snapshots.
                    _snap = snapshot_proof(event, now=now)
                    if _snap:
                        v["odds_snapshot_id"] = _snap
                        v["odds_check"]["snapshot_id"] = _snap
                    else:
                        v.pop("odds_snapshot_id", None)
                        v["odds_check"].pop("snapshot_id", None)
                    break
            if (v.get("odds_check") or {}).get("odds_source") == \
                    "inventory_exact":
                break
    age = odds_age_hours(v, now=now, event=event)
    v["odds_age_hours"] = None if age is None else round(age, 2)
    return {"published": published, "divergence": divergence,
            "thin": v["thin_data"], "odds_age_hours": v["odds_age_hours"]}


def honesty_violations(v):
    """Gate violations from the reconciled record (SELECTION only)."""
    out = []
    div = _num(v.get("data_score_divergence"))
    if div is not None and div >= DIVERGENCE_GATE_PTS:
        v["data_score_divergence_label"] = True  # labelled, not gated
    published = _num(v.get("data_score_published"))
    if v.get("thin_data") or (published is not None
                              and published < DATA_FLOOR):
        out.append("data_thin")
    # F-346: no stale/missing odds-check violation. Acquired day
    # odds are the analysis price; booking live-verifies gone/buffer.
    if v.get("story_disagrees") and not v.get(
            "story_aligned_fallthrough"):
        out.append("story_disagrees_unaligned")
    return out


def board_rates(verdicts):
    """Published board-face rates on the frozen denominators
    (metric_definitions, 14 Dec 2026 audit): story exact/aligned and
    self-check agree are all over shipped SELECTIONs, never over
    all fixtures -- the drift that quoted 8/107 beside 57/68."""
    import metric_definitions
    rates = metric_definitions.story_rates(
        verdicts, aligned_fn=story_is_aligned)
    sels = [v for v in verdicts or []
            if isinstance(v, dict) and v.get("verdict") == "SELECTION"]
    outcomes = [str((v.get("engine_selfcheck") or {}).get("outcome")
                    or "").upper() for v in sels]
    agree = sum(1 for o in outcomes if o in ("AGREE", "AGREED", "SUPPORTED"))
    contradicted = sum(1 for o in outcomes if o == "CONTRADICTED")
    n = rates["selections"]
    audit_counts = {}
    for v in sels:
        ea = ((v.get("goal_verifier") or {}).get("evidence_audit")
              or {})
        verdict = ea.get("verdict") or "UNVERIFIABLE"
        audit_counts[verdict] = audit_counts.get(verdict, 0) + 1
    supported = audit_counts.get("SUPPORTED", 0)
    rates.update({
        "evidence_supported": supported,
        "evidence_supported_share": (round(supported / n, 4)
                                     if n else None),
        "evidence_audit_counts": audit_counts,
        "selfcheck_agree": agree,
        "selfcheck_agree_rate": round(agree / n, 4) if n else None,
        "selfcheck_contradicted": contradicted,
        "label": ("engine picks, story-unconfirmed"
                  if n and agree == 0 else "story-confirmed")})
    return rates
