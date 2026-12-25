"""run_manifest.py — build manifest.json for a GOAT AI run folder
(ORACLE import item 2).

The manifest is the machine-readable contract *of* a run: per-fixture
status, totals, cost, calibration snapshot, typed errors and idempotency
keys. It is written BESIDE checklist.json, never instead of it — the
checklist verifies a run after the fact; the manifest states what the run
was. Integration point (for the coordinator, not this script): run_checklist.py
calls build_manifest() after writing checklist.json, before build_report.py.

Schema version 1. Stdlib only. No live calls. Missing values are null /
"not_available", never fabricated.

Usage:
  python3 run_manifest.py <run_dir> [--verdicts f] [--slips f] [--booking f]
      [--cost f] [--calibration flat-plus-12|interim-backtest-v1]
      [--run-date YYYY-MM-DD] [--out manifest.json]

  --run-date: the run's date; defaults to the run folder's basename, which
    must be a date. Re-run folders (e.g. v6_work) need it set explicitly.

  --cost f: optional JSON file, e.g.
      {"oddspapi_calls": 12, "oddspapi_calls_month_to_date": 40,
       "bookie_calls": 183, "msport_calls": 180}
    Any key may be absent (recorded as "not_available"). If
    oddspapi_calls_month_to_date + oddspapi_calls would exceed the
    250/month cap the run FAILS (CostCapExceededError) before writing.
    Callers that need the diagnostic record anyway (run_checklist.py)
    pass on_cap_breach="record": the breach is recorded as a typed
    error in the manifest and the manifest IS written; the caller
    still FAILs the run.
"""

import hashlib
import json
import math
import os
import re
import sys
import tempfile
from datetime import datetime, timezone, timedelta

from goat_errors import AgentError, make_error
import run_date as _run_date  # one calendar date from any run label

SCHEMA_VERSION = 1
MANIFEST_FILENAME = "manifest.json"

# OddsPapi free tier: 250 calls/month (verified live 1 Dec 2026).
ODDSAPI_MONTHLY_CAP = 250

# Africa/Lagos (WAT) is UTC+1 all year; no daylight saving.
WAT = timezone(timedelta(hours=1))

# Calibration map, interim, from the football-data backtest — plan §15,
# APPROVED 1 Dec 2026 ~04:16 WAT, effective from the 2 Dec run.
# Band key is the implied-probability band; value is the discount in
# points applied to stated confidence before slip ranking.
CALIBRATION_INTERIM_BANDS = {
    "0-10%": -33, "10-20%": -23, "20-30%": -18, "30-40%": -15,
    "40-50%": -11, "50-60%": -11, "60-70%": -9, "70-80%": -12,
}
CALIBRATION_INTERIM = {
    "map_version": "interim-backtest-v1",
    "source": "football-data.co.uk backtest (mechanical Poisson model), "
              "approved 1 Dec 2026 ~04:16 WAT, effective from the 2 Dec run",
    "band_discounts": dict(CALIBRATION_INTERIM_BANDS),
    "corner_extra_discount": -4,
    "anchor_rule": "implied probability below 30% (odds above ~3.33) can "
                   "never anchor a slip (excluded from Strongest 5, Top 3 "
                   "treble and the 3 odds slip)",
    "honest_limit": "bands come from the mechanical Poisson model, not "
                    "from GOAT AI's own live picks — interim only, "
                    "replaced by a calibration fitted on our own results "
                    "after 30 scored days",
}
# The 1 Dec board was analysed, booked and verified under the flat +12
# calibration (plan §15); the interim band map applies from 2 Dec.
CALIBRATION_FLAT_PLUS_12 = {
    "map_version": "flat-plus-12",
    "source": "flat +12 calibration in force for the 1 Dec 2026 board "
              "(plan §15); the interim band map was approved 1 Dec "
              "~04:16 WAT and applies from the 2 Dec run",
    "band_discounts": None,
    "corner_extra_discount": None,
    "anchor_rule": None,
    "honest_limit": "stated confidence = agent judgement, not a fitted "
                    "model; the flat +12 predates the band map",
}
CALIBRATION_PRESETS = {
    "interim-backtest-v1": CALIBRATION_INTERIM,
    "flat-plus-12": CALIBRATION_FLAT_PLUS_12,
}

# No-bet reason codes (plan §6 rule 21). A no-bet without a structured
# code is counted under NO_BET_REASON_MISSING — the gap is recorded,
# never papered over with an invented code.
NO_BET_REASON_MISSING = "no_bet_reason_code_missing"

# Idempotency stages. One key per pipeline stage plus one per booking slip.
IDEMPOTENCY_STAGES = (
    "acquire", "enrich", "analyse", "validate", "slips",
    "checklist", "report", "deliver",
)


class CostCapExceededError(Exception):
    """Raised when the OddsPapi monthly cap would be exceeded. Carries the
    typed AgentError in .error so callers can record it in the manifest."""

    def __init__(self, error):
        super().__init__(error.message)
        self.error = error


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _canonical_json(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, default=str)


def inputs_hash(obj):
    """Stable hash of a JSON-able input object. Two runs over identical
    inputs produce the same hash; any change to the inputs changes it."""
    return hashlib.sha256(_canonical_json(obj).encode("utf-8")).hexdigest()


def idempotency_key(run_date, stage, inputs):
    """Stable idempotency key: sha256(run_date + stage + inputs_hash).

    The same run_date + stage + inputs always yields the same key, so a
    re-run (or a retried booking call) is recognisable as a duplicate
    instead of a new action. Different inputs yield a different key.
    """
    material = f"{run_date}|{stage}|{inputs_hash(inputs)}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _num(v, default=None):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else default


def _verdicts_list(verdicts):
    """Accept a bare list, or a dict with a 'verdicts' list (both shapes
    exist in the archive). Anything else is an empty list — the caller
    (validate_manifest) flags a zero-fixture board."""
    if isinstance(verdicts, list):
        return verdicts
    if isinstance(verdicts, dict) and isinstance(verdicts.get("verdicts"), list):
        return verdicts["verdicts"]
    return []


def _slips_by_name(slips):
    """Slip legs by category name, for every slips-file shape in the
    archive: the daily {date, slips: [{name, legs}]}, the re-run
    {name: {legs}} (e.g. slips_v6_corrected.json: top_10 / top_40), and a
    bare list [{name, legs}]. Mirrors run_checklist.slip_legs_by_name."""
    out = {}
    if isinstance(slips, dict) and isinstance(slips.get("slips"), list):
        for s in slips["slips"]:
            if isinstance(s, dict) and isinstance(s.get("legs"), list):
                out[s.get("name") or "?"] = s["legs"]
    elif isinstance(slips, dict):
        for name, s in slips.items():
            if isinstance(s, dict) and isinstance(s.get("legs"), list):
                out[name] = s["legs"]
            elif isinstance(s, list) and all(
                    isinstance(item, dict) or (isinstance(item, str)
                                               and item.startswith("sr:match:"))
                    for item in s):
                # A bare list of legs. A list of anything else (e.g. the
                # re-run file's "corrections_applied" note list) is not
                # a slip — counting it would inflate totals.slips.
                out[name] = s
    elif isinstance(slips, list):
        for s in slips:
            if isinstance(s, dict) and isinstance(s.get("legs"), list):
                out[s.get("name") or "?"] = s["legs"]
    return out


def _leg_event_id(leg):
    return leg if isinstance(leg, str) else (leg or {}).get("eventId")


def _leg_odds(leg):
    if isinstance(leg, dict):
        return _num(leg.get("odds"))
    return None


# ---------------------------------------------------------------------------
# Cost block — the OddsPapi 250/month cap is machine-enforced.
# ---------------------------------------------------------------------------
def check_cost_cap(cost):
    """Return an AgentError (CONFIG_ERROR / oddspapi_monthly_cap) if the
    OddsPapi usage in `cost` would exceed the monthly cap, else None.

    `cost` keys: oddspapi_calls (this run), oddspapi_calls_month_to_date
    (prior usage this calendar month, excluding this run). Either may be
    absent — then the cap cannot be checked and the result is
    "not_available", never an invented zero.

    A2↔E2 contract decision (integration review 2 Dec 2026): RELAXED.
    cost_json() emits no schema_version/run_date/month/updated_at_utc
    and this reader does not require them — the file is generated fresh
    per run by that run's own counter and consumed in the same run, so
    a stale-month feed cannot arise through the pipeline (only a human
    hand-feeding an old file could, and the baseline's month check
    guards that path). The two consumed keys are the whole contract.
    """
    if not isinstance(cost, dict):
        return None
    calls = cost.get("oddspapi_calls")
    mtd = cost.get("oddspapi_calls_month_to_date")
    if calls is None or mtd is None:
        return None
    if not isinstance(calls, (int, float)) or not isinstance(mtd, (int, float)):
        return make_error(
            "CONFIG_ERROR", "oddspapi_cost_not_numeric",
            "OddsPapi cost figures are not numbers, the cap cannot be checked",
            context={"oddspapi_calls": calls,
                     "oddspapi_calls_month_to_date": mtd},
            retryable="ask-human",
        )
    projected = mtd + calls
    if projected > ODDSAPI_MONTHLY_CAP:
        return make_error(
            "CONFIG_ERROR", "oddspapi_monthly_cap",
            f"OddsPapi usage would exceed the {ODDSAPI_MONTHLY_CAP}/month "
            f"cap: {mtd} used this month + {calls} this run = {projected}",
            context={"monthly_cap": ODDSAPI_MONTHLY_CAP,
                     "month_to_date": mtd, "this_run": calls,
                     "projected": projected},
            # Aligned with call_counter.py (landing 2 Dec 2026): the cap
            # refusal is not retryable — retrying the same run cannot
            # un-exceed a monthly cap. (The non-numeric-cost branch above
            # keeps "ask-human": malformed input may be fixable.)
            retryable="no",
        )
    return None


def build_cost_block(cost):
    """The manifest cost block. Unknown figures are 'not_available'.

    Batch G2 (11 Dec 2026): cost.json is required by close-out OR the
    manifest must say so explicitly. The block therefore always carries
    a top-level status: "recorded" when a cost feed was supplied,
    "not_tracked" (with the reason) when it was absent/empty -- never
    a silent gap and never an invented zero."""
    recorded = isinstance(cost, dict) and bool(cost)
    cost = cost if isinstance(cost, dict) else {}
    calls = cost.get("oddspapi_calls")
    mtd = cost.get("oddspapi_calls_month_to_date")
    if isinstance(calls, (int, float)) and isinstance(mtd, (int, float)):
        projected = mtd + calls
        oddspapi = {
            "calls_this_run": calls,
            "calls_month_to_date_before_run": mtd,
            "projected_month_total": projected,
            "monthly_cap": ODDSAPI_MONTHLY_CAP,
            "remaining_after_run": ODDSAPI_MONTHLY_CAP - projected,
            "within_cap": projected <= ODDSAPI_MONTHLY_CAP,
            "status": "ok" if projected <= ODDSAPI_MONTHLY_CAP else "over_cap",
        }
    else:
        oddspapi = {
            "calls_this_run": calls if isinstance(calls, (int, float)) else None,
            "calls_month_to_date_before_run":
                mtd if isinstance(mtd, (int, float)) else None,
            "projected_month_total": None,
            "monthly_cap": ODDSAPI_MONTHLY_CAP,
            "remaining_after_run": None,
            "within_cap": None,
            "status": "not_available",
        }
    return {
        "status": "recorded" if recorded else "not_tracked",
        "not_tracked_reason": (None if recorded else
                               "cost.json absent or empty at close-out; "
                               "per-run cost explicitly not tracked"),
        "oddspapi": oddspapi,
        "bookie_calls": cost.get("bookie_calls")
        if isinstance(cost.get("bookie_calls"), (int, float)) else None,
        "bookie_calls_status": ("recorded"
                                   if isinstance(cost.get("bookie_calls"), (int, float))
                                   else "not_available"),
        "msport_calls": cost.get("msport_calls")
        if isinstance(cost.get("msport_calls"), (int, float)) else None,
        "msport_calls_status": ("recorded"
                                if isinstance(cost.get("msport_calls"), (int, float))
                                else "not_available"),
    }


# ---------------------------------------------------------------------------
# Manifest construction
# ---------------------------------------------------------------------------
def build_manifest(run_folder, verdicts, slips, booking, errors=None,
                   cost=None, calibration="interim-backtest-v1",
                   source_files=None, run_date=None,
                   on_cap_breach="raise"):
    """Build the manifest dict for a run. Does not write anything.

    run_folder: the run's folder path (used for the manifest's run_dir and
        for hashing source files given as relative paths).
    verdicts: list of verdict dicts, or {"verdicts": [...]}.
    slips: slips data in any archive shape (see _slips_by_name).
    booking: booking data (dict with a "slips" dict) or None if unbooked.
    errors: list of AgentError (or their dicts); defaults to [].
    cost: dict of call counts (see build_cost_block) or None.
    on_cap_breach: "raise" (default) — a cap breach raises
        CostCapExceededError before anything is built; or "record" —
        the breach is recorded as a typed error in the manifest and
        the manifest IS built, so a breached run still gets its
        diagnostic record (the caller still FAILs the run).
    calibration: a preset name ("interim-backtest-v1" / "flat-plus-12")
        or a full calibration-snapshot dict.
    source_files: extra file paths to record hashes for (relative paths
        resolve against run_folder); the two module files are always
        recorded.
    run_date: "YYYY-MM-DD"; defaults to the run folder's basename.

    Raises CostCapExceededError if the OddsPapi cap would be exceeded.
    Raises ValueError on an unknown calibration preset.
    """
    if on_cap_breach not in ("raise", "record"):
        raise ValueError(
            f"on_cap_breach must be 'raise' or 'record', got "
            f"{on_cap_breach!r}")
    # The cap check runs BEFORE anything is written: a run that would
    # breach the cap fails here, not after booking. Default
    # on_cap_breach="raise" preserves that. With "record" (used by
    # run_checklist.py) the breach is recorded as a typed error in the
    # manifest and the manifest IS built, so a breached run still gets
    # its diagnostic record — a run with no manifest.json is a run that
    # cannot be diagnosed from checkable facts. The caller still FAILs
    # the run (rep-calib); only the record-keeping changes.
    cap_error = check_cost_cap(cost)
    if cap_error is not None and on_cap_breach == "raise":
        raise CostCapExceededError(cap_error)

    if run_date is None:
        run_date = _run_date.run_date(run_folder)
    else:
        # A suffixed label passed by a caller is the same seam:
        # the manifest records the calendar date or validation
        # refuses the run it was built to describe.
        run_date = _run_date.calendar_date(run_date) or run_date
    if calibration is None:
        calibration = "interim-backtest-v1"
    if isinstance(calibration, str):
        if calibration not in CALIBRATION_PRESETS:
            raise ValueError(
                f"unknown calibration preset {calibration!r}; expected one "
                f"of {sorted(CALIBRATION_PRESETS)} or a dict"
            )
        calibration_snapshot = dict(CALIBRATION_PRESETS[calibration])
    elif isinstance(calibration, dict):
        calibration_snapshot = dict(calibration)
    else:
        raise ValueError("calibration must be a preset name or a dict")

    vs = _verdicts_list(verdicts)
    slip_legs = _slips_by_name(slips)
    booking_slips = {}
    if isinstance(booking, dict) and isinstance(booking.get("slips"), dict):
        booking_slips = booking["slips"]

    # --- per-fixture status ---
    selections = [x for x in vs if x.get("verdict") == "SELECTION"]
    no_bets = [x for x in vs if x.get("verdict") == "NO_BET"]
    other = [x for x in vs
             if x.get("verdict") not in ("SELECTION", "NO_BET")]
    no_bet_by_reason = {}
    for x in no_bets:
        code = (x.get("no_bet_reason_code") or "").strip()
        no_bet_by_reason[code if code else NO_BET_REASON_MISSING] = \
            no_bet_by_reason.get(code if code else NO_BET_REASON_MISSING, 0) + 1
    pivoted = sum(1 for x in selections if x.get("pivoted"))
    thin_data = sum(1 for x in vs if x.get("thin_data"))

    # --- totals ---
    codes = {}
    combined_odds = {}
    for name, b in booking_slips.items():
        if isinstance(b, dict) and b.get("code"):
            codes[name] = b["code"]
        if isinstance(b, dict) and _num(b.get("totalOdds")) is not None:
            combined_odds[name] = b["totalOdds"]
    # A slip with no booking total falls back to the product of its leg
    # odds in the slips file (analysis odds), marked as such. A slip
    # whose legs carry no odds (bare "sr:match:..." strings, or dict
    # legs without an odds field) gets an explicit null — the combined
    # odds are unknown, never invented — so the manifest still has one
    # entry per slip and validate_manifest still passes. Before this
    # fix the entry was simply missing, the validator refused the
    # manifest, and the run shipped with no manifest.json at all
    # (ratification probe, 1 Dec 2026).
    for name, legs in slip_legs.items():
        if name in combined_odds:
            continue
        odds = [_leg_odds(l) for l in legs]
        if odds and all(o is not None for o in odds):
            prod = 1.0
            for o in odds:
                prod *= o
            combined_odds[name] = round(prod, 2)
        else:
            combined_odds[name] = None

    totals = {
        "fixtures": len(vs),
        "selections": len(selections),
        "no_bets": len(no_bets),
        "other_verdicts": len(other),
        "pivoted_selections": pivoted,
        "thin_data_fixtures": thin_data,
        "slips": len(slip_legs),
        "slip_legs_total": sum(len(l) for l in slip_legs.values()),
        "codes": len(codes),
        "combined_odds_by_slip": combined_odds,
    }

    # --- errors ---
    # A recorded cap breach (on_cap_breach="record") joins the caller's
    # errors as the typed CONFIG_ERROR/oddspapi_monthly_cap — it is the
    # reason validate_manifest accepts an over_cap cost block (see
    # below); an over_cap block WITHOUT this error is still invalid.
    all_errors = list(errors or [])
    if cap_error is not None:
        all_errors.append(cap_error)
    error_dicts = []
    for e in all_errors:
        if isinstance(e, AgentError):
            error_dicts.append(e.to_dict())
        elif isinstance(e, dict) and "code" in e and "retryable" in e:
            error_dicts.append(e)
        else:
            raise ValueError(
                "manifest errors must be AgentError instances or their "
                "dicts (code + retryable required)"
            )

    # --- idempotency keys: one per stage + one per booking slip ---
    stage_inputs = {
        "acquire": {"fixtures": len(vs)},
        "enrich": {"fixtures": len(vs)},
        "analyse": vs,
        "validate": {"verdicts": vs, "slips": slip_legs},
        "slips": slip_legs,
        "checklist": {"verdicts": vs, "slips": slip_legs,
                      "booking": booking_slips},
        "report": {"verdicts": vs, "slips": slip_legs},
        "deliver": {"verdicts": vs, "slips": slip_legs,
                    "codes": codes},
    }
    idempotency_keys = {
        stage: idempotency_key(run_date, stage, stage_inputs[stage])
        for stage in IDEMPOTENCY_STAGES
    }
    for name, legs in slip_legs.items():
        # A slip's booking key depends on the slip's legs only — not on
        # the code (the code is the booking's output). Re-booking the
        # same legs yields the same key: recognisable as a duplicate,
        # never a second slip.
        idempotency_keys[f"book:{name}"] = idempotency_key(
            run_date, f"book:{name}", {"legs": legs})

    # --- source versions: this module + goat_errors + any extra files ---
    sources = {}
    for path in [os.path.abspath(__file__),
                 os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "goat_errors.py")]:
        name = os.path.basename(path)
        try:
            sources[name] = {
                "sha256": file_sha256(path),
                "bytes": os.path.getsize(path),
                "status": "recorded",
            }
        except OSError:
            sources[name] = {"sha256": None, "bytes": None,
                             "status": "not_available"}
    for path in (source_files or []):
        full = path if os.path.isabs(path) else os.path.join(run_folder, path)
        name = os.path.basename(path)
        try:
            sources[name] = {
                "sha256": file_sha256(full),
                "bytes": os.path.getsize(full),
                "status": "recorded",
            }
        except OSError:
            sources[name] = {"sha256": None, "bytes": None,
                             "status": "not_available"}

    now_utc = datetime.now(timezone.utc)
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "run_date": run_date,
        "run_dir": os.path.abspath(run_folder),
        "generated_at_utc": now_utc.isoformat(),
        "generated_at_wat": now_utc.astimezone(WAT).isoformat(),
        "per_fixture_status": {
            "analysed": len(vs),
            "selected": len(selections),
            "no_bet": len(no_bets),
            "other_verdicts": len(other),
            "no_bet_by_reason_code": no_bet_by_reason,
            "pivoted_selections": pivoted,
            "thin_data_fixtures": thin_data,
        },
        "totals": totals,
        "cost": build_cost_block(cost),
        "calibration": calibration_snapshot,
        "errors": error_dicts,
        "idempotency_keys": idempotency_keys,
        "sources": sources,
        "codes": codes,
        # Lane 212, 25 Dec 2026: bind the manifest to the exact
        # slips artefact it describes. A slips rebuild under the
        # same generation identity left manifest.json saying 3 odds
        # empty while slips.json carried four legs at 3.47, and no
        # check flagged it. The binding plus
        # check_manifest_against_run makes that stale state a named
        # failure instead of board truth.
        "artefact_binding": _artefact_binding(run_folder, slips),
    }
    # Delta slice C (14 Dec 2026): as-of + model/code hash snapshot,
    # record-only. Additive block; validate_manifest ignores it, and
    # GOAT_DELTA_MEASUREMENT=0 records the disabled state instead.
    # A snapshot failure must never cost the run its manifest.
    try:
        import delta_measurement
        manifest["delta_snapshot"] = delta_measurement.board_snapshot(
            run_folder,
            code_files=[os.path.abspath(__file__)] + list(source_files or []),
            data_files=[f for f in ("events.json", "coverage.json")
                        if os.path.isfile(os.path.join(run_folder, f))],
            as_of=now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"))
    except Exception as exc:  # record, never block the manifest
        manifest["delta_snapshot"] = {
            "status": "not_available", "mode": "shadow_record_only",
            "doctrine_change": False, "error": type(exc).__name__}
    return manifest


def _canonical_slips_bytes(slips):
    return json.dumps(slips, sort_keys=True,
                      separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def _leg_identity(leg):
    if isinstance(leg, str):
        return leg
    if not isinstance(leg, dict):
        return repr(leg)
    book = leg.get("bookAs") or leg.get("book_as") or {}
    market = (book.get("market_name") or leg.get("market")
              or leg.get("market_name") or "")
    specifier = book.get("specifier") or leg.get("specifier") or ""
    outcome = (book.get("selection_desc") or leg.get("outcome")
               or leg.get("selection_desc") or "")
    return "%s|%s|%s|%s" % (
        leg.get("eventId") or leg.get("event_id") or "",
        market, specifier, outcome)


def _artefact_binding(run_folder, slips):
    """Identity of the exact slips object the totals describe.

    Lane 269 repair: the binding hashes the canonical
    serialisation of the in-memory slips object, never whatever
    slips.json happens to sit on disk beside it, and records
    leg identities per slip. A same-odds leg swap therefore
    fails identity even when names, counts and combined odds
    agree. The disk file is judged against this binding by
    check_manifest_against_run.
    """
    raw = _canonical_slips_bytes(slips)
    return {
        "generation_id": slips.get("generation_id")
        if isinstance(slips, dict) else None,
        "slips_sha256": hashlib.sha256(raw).hexdigest(),
        "slips_bytes": len(raw),
        "slips_binding_kind": "canonical_serialised_slips_object",
        "slip_leg_identities": {
            name: [_leg_identity(leg) for leg in legs]
            for name, legs in _slips_by_name(slips).items()},
    }


def check_manifest_against_run(manifest, run_dir):
    """Problems when manifest.json no longer describes slips.json.

    Lane 212: slips rebuilt under one generation identity left
    the manifest reporting 3 odds empty. Lane 269: a missing
    binding is stale by name, booked slips are compared on leg
    count and identity (their combined odds may carry the
    bookmaker total), and the canonical object hash catches a
    same-odds leg swap. Legacy manifests are today's defect
    class, never a pass.
    """
    problems = []
    if not isinstance(manifest, dict):
        return ["manifest is not an object"]
    slips_path = os.path.join(run_dir, "slips.json")
    try:
        with open(slips_path, encoding="utf-8") as f:
            slips_doc = json.load(f)
    except (OSError, ValueError) as exc:
        return ["manifest cannot be checked: slips.json unreadable "
                "(%s)" % type(exc).__name__]
    binding = manifest.get("artefact_binding")
    if not isinstance(binding, dict) or not binding.get(
            "slips_sha256"):
        problems.append(
            "manifest stale: no artefact binding to the slips "
            "object it describes; rerun manifest, gate and "
            "checklist on the current slips before any booking "
            "or delivery claim")
        binding = binding if isinstance(binding, dict) else {}
    else:
        actual = hashlib.sha256(
            _canonical_slips_bytes(slips_doc)).hexdigest()
        if actual != binding["slips_sha256"]:
            problems.append(
                "manifest stale: slips identity binding mismatch; "
                "slips.json object changed after the manifest "
                "was built (bound sha256 %s, on disk %s); rerun "
                "manifest, gate and checklist on the current "
                "slips before any booking or delivery claim"
                % (str(binding["slips_sha256"])[:12], actual[:12]))
    bound_gen = binding.get("generation_id")
    disk_gen = (slips_doc.get("generation_id")
                if isinstance(slips_doc, dict) else None)
    if bound_gen and disk_gen and bound_gen != disk_gen:
        problems.append(
            "manifest stale: bound generation %s but slips.json "
            "generation is %s" % (bound_gen, disk_gen))
    def recorded_object(container, key, label):
        # Absent is judged by the stale arms below. Present
        # but not an object is malformed by name even when
        # falsy: codes [], codes 0, totals [] and totals 0
        # never read as an empty object (lane 393).
        if key not in container:
            return {}
        value = container.get(key)
        if isinstance(value, dict):
            return value
        problems.append(
            "manifest malformed: %s recorded %r is not an "
            "object; rerun manifest, gate and checklist on the "
            "current slips" % (label, value))
        return {}

    totals = recorded_object(manifest, "totals", "totals")
    recorded = recorded_object(
        totals, "combined_odds_by_slip",
        "totals.combined_odds_by_slip")
    codes = recorded_object(manifest, "codes", "codes")
    slip_legs = _slips_by_name(slips_doc)
    bound_identities = binding.get("slip_leg_identities")
    if isinstance(bound_identities, dict):
        for name, legs in slip_legs.items():
            actual_ids = [_leg_identity(leg) for leg in legs]
            if bound_identities.get(name) != actual_ids:
                problems.append(
                    "manifest stale: %s leg identity recorded %r "
                    "but slips.json carries %r; rerun manifest, "
                    "gate and checklist on the current slips"
                    % (name, bound_identities.get(name), actual_ids))
        for name in bound_identities:
            if name not in slip_legs:
                problems.append(
                    "manifest stale: slip %r leg identity recorded "
                    "in the binding is not in slips.json" % name)
    elif binding.get("slips_sha256"):
        problems.append(
            "manifest stale: artefact binding carries no slip "
            "leg identities; booked leg identity is unproven")
    for name, legs in slip_legs.items():
        if name not in recorded:
            continue
        if name in codes:
            continue  # identity and count judged above and below
        odds = [_leg_odds(leg) for leg in legs]
        expected = None
        if odds and all(o is not None and math.isfinite(o)
                        for o in odds):
            expected = 1.0
            for o in odds:
                expected *= o
            expected = round(expected, 2)
            if not math.isfinite(expected):
                expected = None
        got = recorded.get(name)
        if expected is None and got is None:
            continue
        got_number = None
        if isinstance(got, (int, float)) and not isinstance(got, bool):
            got_number = float(got)
        if got is not None and (got_number is None
                                or not math.isfinite(got_number)):
            # A malformed total refuses by name in every caller,
            # booking composition and delivery alike (lane 361).
            # Non-finite odds are malformed too: NaN comparisons
            # never trip, so NaN must refuse before the stale
            # comparison, never pass it (lane 393). It never
            # raises out of the stale check.
            problems.append(
                "manifest malformed: %s combined odds recorded "
                "%r is not a finite number; rerun manifest, gate "
                "and checklist on the current slips" % (name, got))
            continue
        if (expected is None or got_number is None
                or abs(got_number - expected) > 0.011):
            problems.append(
                "manifest stale: %s combined odds recorded %r but "
                "slips.json carries %d leg(s) combining to %r; "
                "rerun manifest, gate and checklist on the current "
                "slips" % (name, got, len(legs), expected))
    for name in recorded:
        if name not in slip_legs:
            problems.append(
                "manifest stale: slip %r recorded in the manifest "
                "is not in slips.json under that name" % name)
    for name in slip_legs:
        if name not in recorded:
            problems.append(
                "manifest stale: slip %r in slips.json has no "
                "manifest entry" % name)
    recorded_legs = totals.get("slip_legs_total")
    actual_legs = sum(len(legs) for legs in slip_legs.values())
    if recorded_legs is not None and recorded_legs != actual_legs:
        problems.append(
            "manifest stale: slip_legs_total recorded %r but "
            "slips.json carries %d leg(s)"
            % (recorded_legs, actual_legs))
    return problems

def write_manifest_atomic(path, manifest):
    """Write manifest.json atomically (temp file + os.replace), the same
    pattern run_checklist.py uses for checklist.json, so a crash cannot
    leave a half-written manifest."""
    run_dir = os.path.dirname(os.path.abspath(path))
    problems = validate_manifest(
        manifest,
        run_dir=run_dir if os.path.exists(
            os.path.join(run_dir, "slips.json")) else None)
    if problems:
        raise ValueError(
            "refusing to write an invalid manifest: " + "; ".join(problems))
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)),
                               prefix=".manifest-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path


def validate_manifest(manifest, run_dir=None):
    """Return a list of problems with a manifest dict (empty = valid).
    Fail-closed: a missing required field, a wrong schema version, totals
    that do not reconcile, a breached cost cap, a malformed idempotency
    key or an untyped error are all problems."""
    problems = []
    if not isinstance(manifest, dict):
        return ["manifest is not an object"]
    required = ("schema_version", "run_date", "generated_at_utc",
                "generated_at_wat", "per_fixture_status", "totals",
                "cost", "calibration", "errors", "idempotency_keys",
                "sources", "codes")
    for field in required:
        if field not in manifest:
            problems.append(f"missing required field: {field}")
    if manifest.get("schema_version") != SCHEMA_VERSION:
        problems.append(
            f"bad schema_version: {manifest.get('schema_version')!r}, "
            f"expected {SCHEMA_VERSION}")
    run_date = manifest.get("run_date")
    if isinstance(run_date, str):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", run_date):
            problems.append(f"run_date is not YYYY-MM-DD: {run_date!r}")
    elif "run_date" in manifest:
        problems.append(f"run_date is not a string: {run_date!r}")

    pfs = manifest.get("per_fixture_status")
    totals = manifest.get("totals")
    if isinstance(pfs, dict) and isinstance(totals, dict):
        if pfs.get("analysed") != totals.get("fixtures"):
            problems.append(
                "per_fixture_status.analysed "
                f"({pfs.get('analysed')}) != totals.fixtures "
                f"({totals.get('fixtures')})")
        if pfs.get("selected", 0) + pfs.get("no_bet", 0) + \
                pfs.get("other_verdicts", 0) != pfs.get("analysed"):
            problems.append(
                "per-fixture counts do not reconcile: selected + no_bet + "
                "other_verdicts != analysed")
        if pfs.get("no_bet", 0) != sum(
                (pfs.get("no_bet_by_reason_code") or {}).values()):
            problems.append(
                "no_bet_by_reason_code counts do not sum to no_bet")
        if totals.get("codes") != len(manifest.get("codes") or {}):
            problems.append(
                "totals.codes does not match the number of codes recorded")
        if totals.get("slips") is not None and isinstance(
                totals.get("combined_odds_by_slip"), dict):
            if len(totals["combined_odds_by_slip"]) != totals["slips"]:
                problems.append(
                    "combined_odds_by_slip has an entry per slip expected: "
                    f"{len(totals['combined_odds_by_slip'])} entries for "
                    f"{totals['slips']} slips")
            for slip_name, value in \
                    totals["combined_odds_by_slip"].items():
                # A null entry is honest ("odds unknown for this slip");
                # anything else that is not a number is a corrupt value.
                if value is not None and not isinstance(value, (int, float)):
                    problems.append(
                        f"combined_odds_by_slip[{slip_name!r}] is neither "
                        f"a number nor null: {value!r}")

    cost = manifest.get("cost")
    if isinstance(cost, dict):
        od = cost.get("oddspapi")
        if isinstance(od, dict):
            # An over_cap cost block is valid ONLY when the breach is
            # recorded as the typed CONFIG_ERROR/oddspapi_monthly_cap
            # in errors[] (build_manifest on_cap_breach="record"). An
            # unrecorded over_cap block is still a problem: the breach
            # must be diagnosable from the manifest itself.
            breach_recorded = any(
                isinstance(e, dict) and e.get("code") == "CONFIG_ERROR"
                and e.get("subtype") == "oddspapi_monthly_cap"
                for e in (manifest.get("errors") or []))
            if od.get("status") == "over_cap" and not breach_recorded:
                problems.append(
                    "OddsPapi monthly cap exceeded: projected "
                    f"{od.get('projected_month_total')} > cap "
                    f"{od.get('monthly_cap')} (breach not recorded as a "
                    "typed error)")
            if od.get("within_cap") is False and not breach_recorded:
                problems.append("OddsPapi within_cap is false")

    cal = manifest.get("calibration")
    if isinstance(cal, dict):
        if not cal.get("map_version"):
            problems.append("calibration.map_version is missing")
    elif "calibration" in manifest:
        problems.append("calibration is not an object")

    errors = manifest.get("errors")
    if isinstance(errors, list):
        for i, e in enumerate(errors):
            if not isinstance(e, dict):
                problems.append(f"errors[{i}] is not an object")
                continue
            if not e.get("code"):
                problems.append(f"errors[{i}] has no code")
            if e.get("retryable") not in ("yes", "no", "ask-human"):
                problems.append(
                    f"errors[{i}] has no valid retryable flag: "
                    f"{e.get('retryable')!r}")
    elif "errors" in manifest:
        problems.append("errors is not a list")

    if run_dir:
        problems.extend(check_manifest_against_run(manifest, run_dir))

    keys = manifest.get("idempotency_keys")
    if isinstance(keys, dict):
        for stage in IDEMPOTENCY_STAGES:
            if stage not in keys:
                problems.append(f"missing idempotency key for stage: {stage}")
        for k, v in keys.items():
            if not isinstance(v, str) or not re.fullmatch(r"[0-9a-f]{64}", v):
                problems.append(
                    f"idempotency key {k!r} is not a 64-hex sha256: {v!r}")
    elif "idempotency_keys" in manifest:
        problems.append("idempotency_keys is not an object")

    return problems


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return 2
    run_dir = os.path.abspath(args[0])
    if "--check" in args[1:]:
        try:
            existing = _load_json(os.path.join(run_dir, MANIFEST_FILENAME))
        except (OSError, ValueError) as exc:
            print("run_manifest: manifest.json unreadable (%s)"
                  % type(exc).__name__)
            return 1
        problems = validate_manifest(existing, run_dir=run_dir)
        for problem in problems:
            print("run_manifest: " + problem)
        if problems:
            return 1
        print("run_manifest: manifest matches slips.json on disk")
        return 0
    opt = {"verdicts": "verdicts.json", "slips": "slips.json",
           "booking": None, "cost": None,
           "calibration": "interim-backtest-v1",
           "run-date": None, "on-cap-breach": "raise",
           "out": MANIFEST_FILENAME}
    i = 1
    while i < len(args):
        if args[i].startswith("--") and i + 1 < len(args):
            opt[args[i][2:]] = args[i + 1]
            i += 2
        else:
            print(f"run_manifest: ignoring unexpected argument {args[i]!r}")
            i += 1

    def p(name):
        return os.path.join(run_dir, name) if name else None

    verdicts = _load_json(p(opt["verdicts"])) if opt["verdicts"] and os.path.exists(p(opt["verdicts"])) else []
    slips = _load_json(p(opt["slips"])) if opt["slips"] and os.path.exists(p(opt["slips"])) else {}
    booking = _load_json(p(opt["booking"])) if opt["booking"] and os.path.exists(p(opt["booking"])) else None
    cost = _load_json(p(opt["cost"])) if opt["cost"] and os.path.exists(p(opt["cost"])) else None

    try:
        manifest = build_manifest(
            run_dir, verdicts, slips, booking,
            cost=cost, calibration=opt["calibration"],
            run_date=opt["run-date"],
            on_cap_breach=opt["on-cap-breach"])
    except CostCapExceededError as e:
        print(f"run_manifest: COST CAP EXCEEDED — {e.error.message}")
        print("run_manifest: refusing to build the manifest; "
              "no further OddsPapi calls this month.")
        return 1
    out_path = p(opt["out"])
    write_manifest_atomic(out_path, manifest)
    breach = [e for e in manifest["errors"]
              if e.get("subtype") == "oddspapi_monthly_cap"]
    if breach:
        # Record mode: the manifest was written WITH the breach
        # recorded, but the run still fails — the cap is a hard stop.
        print(f"run_manifest: COST CAP EXCEEDED — {breach[0]['message']}")
        print("run_manifest: manifest written with the breach recorded; "
              "no further OddsPapi calls this month.")
        return 1
    t = manifest["totals"]
    print(f"manifest: {t['fixtures']} fixtures, {t['selections']} selections, "
          f"{t['no_bets']} no-bets, {t['slips']} slips, {t['codes']} codes")
    print(f"wrote {out_path} (schema v{manifest['schema_version']}, "
          f"run {manifest['run_date']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
