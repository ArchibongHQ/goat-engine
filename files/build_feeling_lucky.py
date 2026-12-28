#!/usr/bin/env python3
"""Build the daily "Feeling Lucky" slip from the delivered board.

Feeling Lucky plan (Peter approved 4 Dec 2026):
~/workspace/your_files/daily-oracle-plan/feeling-lucky-plan-2026-12-04.md

Selection: a fixture qualifies only if ALL of these hold
(thresholds approved by Peter 16 Dec 2026, permanent):
  1. Supported-only: slip_builder.eligibility() (engine self-check audit ==
     SUPPORTED, no strong disagreement), the same contract as the board.
  2. Calibrated edge (verdict value_edge) >= +5.
  3. Band-discounted confidence >= 65.
  4. Combined score >= 55 (applies with the Phase 7 flag on or off;
     the 16 Dec approval supersedes the Phase 7 removal).
  5. Point EV (verdict ev_value) > 0. A missing ev_value fails.
  6. Lower-bound EV (verdict lb_ev) >= -0.20 when stamped. lb_ev is
     stamped only on some boards, so a missing stamp passes and is
     counted as lb_ev_missing_passed, never treated as a value.
  7. No Under-direction market (defense check; rule 17 already forbids
     Under selections in the engine; a hit here would mean an engine
     violation, so it is logged, not silently dropped).
  8. Kickoff more than 10 minutes after the booking time (--as-of,
     default now), re-checked at build time.
  9. Not SRL (defense check; SRL never reaches verdicts).
 10. Coherence fence (19 Dec 2026): confidence and de-vigged implied
     must cohere with the booked price. A leg priced 250.00 cannot
     carry 65.1 percent confidence or 33.0 percent implied; that is
     a pricing identity failure, never value. Labels alone do not
     exclude: every qualifying leg today carries quarantine labels,
     so the fence judges the numbers, not the label.

One pick per fixture (the board's selection). Legs rank by calibrated
edge desc, then confidence desc, then combined score desc (flag OFF);
with the flag ON the combined-score tie-break is gone and equal
edge+confidence legs keep board order. Up to 8 legs, never a quota. If 0 qualify, no slip is built and the
"no slip today" message is what goes out (see send_feeling_lucky.py).

Reads verdicts.json from --run-dir (default GOAT_RUN_DIR or today's run
folder). Writes feeling_lucky.json to --out-dir (default the run folder).
--dry-run accepts the flag for interface consistency (the builder writes
only a file, so it behaves the same; use --out-dir to keep a dry-run
out of a delivered board folder).

Usage:
    python3 build_feeling_lucky.py --run-dir <run folder> [--as-of ISO]
        [--out-dir <dir>] [--dry-run]
"""
import argparse
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
from datetime import datetime, timezone

# slip_builder lives in the run folder (the copy the board used) with the
# live files dir as fallback, the same pattern book_main_slips.py uses.
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/files"))
sys.path.insert(0, _HERE)
import slip_builder  # noqa: E402
import board_generation  # noqa: E402
import delivery_receipts  # noqa: E402
from market_register import is_gg_no, is_under_direction as _shared_is_under_direction  # noqa: E402

try:
    import goat_scoring as _gs  # noqa: E402  Phase 7: the flag read
    # for the combined-score gate / tie-break. Guarded: without it
    # the flag reads OFF and the old behaviour holds exactly.
except ImportError:
    _gs = None


def _phase7_off():
    """True when the Phase 7 flag is OFF (or goat_scoring is
    unavailable or pre-Phase-7): the combined-score gate and
    tie-break apply exactly as before. Defensive getattr: this
    module's goat_scoring resolves from the live dir in some
    layouts, whose pre-Phase-7 module has no phase7_objective."""
    fn = getattr(_gs, "phase7_objective", None) \
        if _gs is not None else None
    return not (fn and fn())

LEGACY_FINGERPRINT = "legacy-unfingerprinted"


def board_fingerprint(board):
    """Identity of the board a slip was built from (18 Dec 2026).

    Hash of date, run and each verdict's fixture, verdict, market,
    outcome and specifier. Odds and rationale are left out: a price
    move is not a new board, a changed selection is."""
    rows = []
    for v in board.get("verdicts") or []:
        fixture = v.get("eventId") or "|".join(
            str(v.get(k) or "") for k in ("home", "away", "kickoff_wat"))
        rows.append([fixture, v.get("verdict"), v.get("market"),
                     v.get("outcome"), v.get("specifier")])
    payload = {"date": board.get("date"), "run": board.get("run"),
               "verdicts": rows}
    return hashlib.sha256(json.dumps(
        payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _existing_slip(out_dir):
    try:
        with open(os.path.join(out_dir, "feeling_lucky.json"),
                  encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def done_guard_state(out_dir, fingerprint):
    """fresh / done / stale for the Feeling Lucky done-guard.

    Done means a message was already sent for THIS board
    fingerprint. A message from a replaced board, or a legacy
    slip with no fingerprint, is stale: rebuild is allowed and
    the new slip records what it supersedes."""
    if not os.path.exists(os.path.join(
            out_dir, "feeling_lucky_message.txt")):
        return "fresh"
    existing = _existing_slip(out_dir) or {}
    if existing.get("board_fingerprint") == fingerprint:
        return "done"
    return "stale"


EDGE_MIN = 5.0
CONF_MIN = 65
COMBINED_MIN = 55
LB_EV_MIN = -0.20
MAX_LEGS = 8
KICKOFF_BUFFER_MIN = 10


def _parse_time(text):
    if not text:
        return None
    try:
        t = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t


def _is_under_direction(v):
    """True when the selection is an Under-direction market.

    The outcome desc decides: a leading 'Under' is Under-direction.
    'BTTS No' is Under-direction too. 'Both Halves Under 1.5 - No' is
    NOT Under-direction (betting NO on both-halves-under is an
    Over-direction bet, and it is in the low-variance family set).
    The market NAME is never used: 'Over/Under' carries both sides.
    """
    # One fence, one home: market_register.is_under_direction.
    # The local copy missed Both Halves Under Yes and Or Under
    # combos. Both Halves Under 1.5 - No stays allowed.
    return _shared_is_under_direction(
        v.get("market"), v.get("outcome"), v.get("market_family"))


def _is_srl(v):
    league = v.get("league") or ""
    if "SRL" in league:
        return True
    for team in (v.get("home") or "", v.get("away") or ""):
        if team.endswith("Srl"):
            return True
    return False


def _one_line_reason(v):
    """One data-backed reason line from the verdict's rationale."""
    r = (v.get("rationale") or "").strip()
    if r:
        # First sentence, cleaned of newlines, capped at 160 chars.
        first = re.split(r"(?<=[.!?])\s+", r.replace("\n", " ").strip())[0]
        if len(first) > 160:
            first = first[:157].rsplit(" ", 1)[0] + "..."
        return first
    return (f"Calibrated edge +{v.get('value_edge')} at "
            f"{v.get('confidence')}% confidence.")


def select_legs(verdicts, cfg, as_of):
    """Return (legs, excluded) where excluded maps reason -> count."""
    legs = []
    excluded = {}
    for v in verdicts:
        if v.get("verdict") != "SELECTION":
            excluded["not_selection"] = excluded.get("not_selection", 0) + 1
            continue
        ok, why = slip_builder.eligibility(v, cfg)
        if not ok:
            excluded[f"eligibility:{why}"] = \
                excluded.get(f"eligibility:{why}", 0) + 1
            continue
        if (v.get("value_edge") if v.get("value_edge") is not None else -99) < EDGE_MIN:
            excluded["edge_below_5"] = excluded.get("edge_below_5", 0) + 1
            continue
        if (v.get("confidence") or 0) < CONF_MIN:
            excluded["confidence_below_65"] = \
                excluded.get("confidence_below_65", 0) + 1
            continue
        # Combined gate applies with the Phase 7 flag on or off
        # (Peter approval 16 Dec 2026 supersedes the Phase 7 removal).
        if (v.get("combined_score") or 0) < COMBINED_MIN:
            excluded["combined_below_55"] = \
                excluded.get("combined_below_55", 0) + 1
            continue
        ev = v.get("ev_value")
        if ev is None or ev <= 0:
            excluded["point_ev_not_positive"] = \
                excluded.get("point_ev_not_positive", 0) + 1
            continue
        lb = v.get("lb_ev")
        if lb is not None and lb < LB_EV_MIN:
            excluded["lb_ev_below_-0.20"] = \
                excluded.get("lb_ev_below_-0.20", 0) + 1
            continue
        if lb is None:
            excluded["lb_ev_missing_passed"] = \
                excluded.get("lb_ev_missing_passed", 0) + 1
        if _is_under_direction(v):
            excluded["under_direction"] = \
                excluded.get("under_direction", 0) + 1
            continue
        odds = v.get("odds")
        try:
            odds = float(odds)
        except (TypeError, ValueError):
            odds = None
        if odds and odds > 1.0:
            price_implied = 100.0 / odds
            implied = v.get("implied_prob")
            if (v.get("confidence") or 0) - price_implied > 25.0 or (
                    implied is not None
                    and float(implied) - price_implied > 5.0):
                excluded["coherence_price_mismatch"] = \
                    excluded.get("coherence_price_mismatch", 0) + 1
                continue
        if _is_srl(v):
            excluded["srl"] = excluded.get("srl", 0) + 1
            continue
        ko = _parse_time(v.get("kickoff_wat"))
        if ko is None:
            excluded["no_kickoff"] = excluded.get("no_kickoff", 0) + 1
            continue
        if (ko - as_of).total_seconds() <= KICKOFF_BUFFER_MIN * 60:
            excluded["kickoff_too_close"] = \
                excluded.get("kickoff_too_close", 0) + 1
            continue
        legs.append(v)
    if _phase7_off():
        legs.sort(key=lambda z: (-(z.get("value_edge") or -99),
                                 -(z.get("confidence") or 0),
                                 -(z.get("combined_score") or 0)))
    else:
        # Phase 7: the combined-score tie-break is gone; equal
        # edge+confidence legs keep board order (stable sort).
        legs.sort(key=lambda z: (-(z.get("value_edge") or -99),
                                 -(z.get("confidence") or 0)))
    return legs[:MAX_LEGS], excluded


def _leg_record(v):
    return {
        "eventId": v.get("eventId"),
        "home": v.get("home"),
        "away": v.get("away"),
        "league": v.get("league"),
        "kickoff_wat": v.get("kickoff_wat"),
        "market": v.get("market"),
        "outcome": v.get("outcome"),
        "odds": v.get("odds"),
        "market_id": v.get("market_id"),
        "specifier": v.get("specifier"),
        "bookAs": v.get("bookAs") or {},
        "value_edge": v.get("value_edge"),
        "raw_edge": v.get("raw_edge"),
        "confidence": v.get("confidence"),
        "combined_score": v.get("combined_score"),
        "ev_value": v.get("ev_value"),
        "lb_ev": v.get("lb_ev"),
        "reason": _one_line_reason(v),
        "rationale": v.get("rationale") or "",
    }


def _atomic_write_json(path, doc):
    """Atomic JSON write: readers never see a half written slip.

    Inputs: target path and the document dict. Outputs: none; the
    file holds indent 2 JSON with keys in insertion order and no
    trailing newline, exactly as before. Failure behaviour: the
    temp is an exclusive mkstemp inode in the target folder, so a
    planted link at a fixed temp name or at the target is never
    written through. Existing permission bits are preserved with
    special bits masked, a new file gets 0o644, and a failed
    write removes only its own temp, keeps the old target, and
    re-raises.
    """
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    try:
        st = os.lstat(path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder,
                               prefix=".feeling-lucky-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", default=None)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--as-of", default=None,
                    help="ISO booking time for the kickoff filter "
                         "(default: now). Use a past time only for a "
                         "dry-run on an old board.")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    run_dir = args.run_dir or os.environ.get("GOAT_RUN_DIR") or \
        os.path.expanduser(f"~/workspace/daily-runs/{today}")
    out_dir = args.out_dir or run_dir
    as_of = _parse_time(args.as_of) or datetime.now(timezone.utc)

    verdicts_path = os.path.join(run_dir, "verdicts.json")
    with open(verdicts_path, encoding="utf-8") as f:
        board = json.load(f)
    verdicts = board.get("verdicts") or []
    try:
        # Acceptance judges the merged delivery declaration set,
        # including legacy correction sibling files. Resolve
        # against its top level latest generation only, so older
        # correction rows do not create a false conflict.
        delivery_doc = delivery_receipts.load_delivery_receipts_set(
            run_dir)
        delivery_source = None
        if isinstance(delivery_doc, dict):
            delivery_source = {
                "generation_id": delivery_doc.get("generation_id"),
                "generation_conflict": delivery_doc.get(
                    "generation_conflict")}
        generation_id = board_generation.resolve_generation(
            board,
            board_generation.load_json_doc(
                os.path.join(run_dir, "slips.json")),
            board_generation.load_json_doc(
                os.path.join(run_dir, "arbiter_record.json")),
            board_generation.load_json_doc(
                os.path.join(run_dir, "release_gate.json")),
            board_generation.load_json_doc(
                os.path.join(run_dir, "suite_result.json")),
            delivery_source,
            run_dir=run_dir)
    except (board_generation.GenerationConflict,
            delivery_receipts.ReceiptError) as exc:
        print("FATAL: generation identity conflict, Feeling Lucky "
              "build refused: %s" % exc)
        return 2
    if board.get("date") != today and not args.dry_run:
        print(f"WARNING: board date {board.get('date')} != today {today} "
              f"(run {board.get('run')})")

    fingerprint = board_fingerprint(board)
    state = done_guard_state(out_dir, fingerprint)
    if state == "done" and not args.dry_run:
        print("feeling_lucky: already built and sent for this "
              "board fingerprint; done, nothing rebuilt")
        return 0
    existing = _existing_slip(out_dir) or {}
    supersedes = None
    if state == "stale":
        supersedes = existing.get("board_fingerprint") \
            or LEGACY_FINGERPRINT

    cfg_path = os.path.join(run_dir, "slips_config.json")
    if not os.path.exists(cfg_path):
        cfg_path = os.path.expanduser(
            "~/workspace/goals/daily-oracle-report-pipeline/files/slips_config.json")
    cfg = slip_builder.load_config(cfg_path)

    legs, excluded = select_legs(verdicts, cfg, as_of)
    total = 1.0
    for leg in legs:
        total *= float(leg.get("odds") or 1.0)
    total = round(total, 2)

    out = {
        "date": board.get("date"),
        "generation_id": generation_id,
        "board_fingerprint": fingerprint,
        "supersedes_board_fingerprint": supersedes,
        "revised": supersedes is not None,
        "built_at_utc": datetime.now(timezone.utc).isoformat(),
        "as_of_utc": as_of.isoformat(),
        "run_dir": run_dir,
        "thresholds": {
            "calibrated_edge_min": EDGE_MIN,
            "confidence_min": CONF_MIN,
            "combined_score_min": COMBINED_MIN,
            "point_ev_min_exclusive": 0,
            "lb_ev_min": LB_EV_MIN,
            "max_legs": MAX_LEGS,
            "kickoff_buffer_min": KICKOFF_BUFFER_MIN,
        },
        "qualifying_legs": len(legs),
        "total_odds": total if legs else None,
        "legs": [_leg_record(v) for v in legs],
        "excluded": excluded,
        "code": None,
    }
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "feeling_lucky.json")
    _atomic_write_json(out_path, out)
    print(f"feeling_lucky: {len(legs)} legs, total odds {total if legs else '-'}")
    print(f"excluded: {excluded}")
    for leg in out["legs"]:
        print(f"  {leg['home']} v {leg['away']} | {leg['market']} "
              f"{leg['outcome']} @{leg['odds']} | edge {leg['value_edge']} "
              f"conf {leg['confidence']} combined {leg['combined_score']}")
    if not legs:
        print("NO SLIP: no fixture met the thresholds (see excluded counts)")
    print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
