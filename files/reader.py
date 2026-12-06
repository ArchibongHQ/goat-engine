"""LLM reader — the P2R advisory pass (OD13).

Placement (design ``goat_verifier_merge_design.md`` §2): the reader
runs AFTER ``goat_verifier.py`` writes the verdict file. It reads
the finished board (verdicts + slips + enrichment + the
deterministic P2 outcomes) and returns, per leg, KEEP / DOWNGRADE /
VETO. It writes ONLY its own result file (``reader_result_<date>
.json``). It never touches the verdict file, the verdicts, or the
slips, and it never changes the gate's verdict or exit code. The
deterministic verifier stays the decider.

Contract pin (review fix, 1 Dec 2026): the reader reads the
POST-SWAP board — the verdicts and slips files it is given must be
the post-swap versions the gate wrote. Every slip leg is
cross-checked against its verdict (market/outcome/specifier/odds);
a leg that disagrees is recorded ``evidence_mismatch`` and keeps its
deterministic verdict, unread. The reader never judges the wrong
market.

What the reader may judge (bounded — the prompt says the same):
  (a) rationale–evidence mismatch — the rationale's key claim is
      absent from, or contradicted by, the evidence trail;
  (b) overconfidence vs evidence thinness — claimed confidence high
      relative to sample sizes / previews;
  (c) preview contradiction — rule-16 previews with second-source
      confirmation consistently contradict the pick direction.
      LIMIT: the board artifacts record only the preview COUNT —
      direction and second-source confirmations are not recorded —
      so on the current board (c) can only be judged as thin
      preview evidence, never as a contradiction of a recorded
      direction. A veto on previews alone needs direction evidence
      the pipeline does not yet record.
  (d) material data error — a wrong team/league/market fact in the
      rationale.
It may NOT re-decide arithmetic (P2's job), invent data, select or
add a market, swap, remove, or override any deterministic threshold.

Validation pipeline per leg (fail-closed at every step):
  model JSON -> schema + guardrails -> grounding check -> (at most
  ONE correction turn, shared across the validation and grounding
  stages) -> record. Any failure at any step means the leg keeps its
  deterministic verdict and the failure is recorded. A VETO
  attaches the READER_VETO label; a DOWNGRADE attaches a confidence
  haircut annotation for the report layer. Neither changes the
  deterministic verdict, the combined score, or slip membership.

Kill switch: GOAT_READER_ENABLED must be "1" or the pass is
skipped (status reader_disabled, exit 0, no model calls). The kill
switch is ABSOLUTE — it is not bypassed by --fake-model (fakes are
for tests and demos and also require the switch on). A missing
GOAT_LLM_API_KEY means the pass is skipped (reader_skipped: no_key),
never silently stubbed with a fake model. A key with no live
adapter wired means the pass is skipped (reader_skipped:
no_live_adapter), never recorded as a "complete" board of per-leg
model errors.

Exit codes: 0 = pass completed, skipped, or disabled (status is in
the result file); 2 = usage error / unreadable inputs (including a
malformed params file). The gate never depends on this exit code.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timezone, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from reader_constants import (
    ABSTENTION, DECISION_DOWNGRADE, DECISION_KEEP, DECISION_VETO,
    ENV_READER_ENABLED, HAIRCUT_LADDER, MAX_CORRECTION_TURNS,
    MIN_GROUNDED_FACTS, READER_VERSION, READER_VETO_LABEL, TIER_MID,
    VALID_DECISIONS, VETO_MIN_EVIDENCE_CITATIONS, VETO_RATE_ALERT,
)
from reader_evidence import (
    _no_dup_object, build_evidence, leg_verdict_mismatch, load_json,
    p2_outcomes_by_id, slip_combined_odds, slip_legs_by_name,
    team_names_from_verdicts, verdict_list,
)
from reader_grounding import (
    check_grounding, correction_prompt, grounded_fact_count,
    validation_correction_prompt,
)
from reader_model import (
    SYSTEM_PROMPT, EnvModelClient, FakeModel, LiveModelNotWiredError,
    MissingModelKeyError, ModelRouter,
)

WAT = timezone(timedelta(hours=1))

# A model reply is a short JSON object (reason <= 600 chars). Anything
# far larger is not a reply — it is a runaway payload.
MAX_REPLY_CHARS = 8192
MAX_CITATIONS = 50


def _now_iso():
    return datetime.now(WAT).isoformat(timespec="seconds")


def _today_wat():
    return datetime.now(WAT).strftime("%Y-%m-%d")


def _prompt_hash(system, evidence_text):
    return hashlib.sha256(
        (system + "\n" + evidence_text).encode("utf-8")).hexdigest()[:16]


def _strip_fences(text):
    """Tolerate a ```json fenced reply; content tolerance is zero —
    the JSON inside must still validate exactly."""
    text = (text or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


def _is_int(value):
    """Strict int: bool and float are not ints (10.0 is not 10)."""
    return isinstance(value, int) and not isinstance(value, bool)


def resolve_params(raw):
    """Validate the params file and fill defaults from the constants.

    The tunables live in reader_params.json and are READ here — the
    code never silently ignores them. Raises ValueError on a
    malformed value (the caller maps it to exit 2)."""
    raw = raw or {}
    if not isinstance(raw, dict):
        raise ValueError("params file is not a JSON object")
    params = {}
    max_chars = raw.get("max_reason_chars", 600)
    if not _is_int(max_chars) or max_chars <= 0:
        raise ValueError("max_reason_chars must be a positive integer")
    params["max_reason_chars"] = max_chars
    alert = raw.get("veto_rate_alert", VETO_RATE_ALERT)
    if not isinstance(alert, (int, float)) or isinstance(alert, bool) \
            or not (0.0 < float(alert) < 1.0):
        raise ValueError("veto_rate_alert must be a number in (0, 1)")
    params["veto_rate_alert"] = float(alert)
    ladder = raw.get("haircut_ladder", list(HAIRCUT_LADDER))
    if not isinstance(ladder, list) or not ladder \
            or any(not _is_int(h) for h in ladder) \
            or any(h not in HAIRCUT_LADDER for h in ladder) \
            or 0 not in ladder:
        raise ValueError(
            "haircut_ladder must be a non-empty list of values from %s "
            "containing 0" % (list(HAIRCUT_LADDER),))
    params["haircut_ladder"] = list(ladder)
    turns = raw.get("max_correction_turns", MAX_CORRECTION_TURNS)
    if not _is_int(turns) or turns < 0:
        raise ValueError("max_correction_turns must be a non-negative integer")
    params["max_correction_turns"] = turns
    min_cites = raw.get("veto_min_evidence_citations",
                        VETO_MIN_EVIDENCE_CITATIONS)
    if not _is_int(min_cites) or min_cites < 1:
        raise ValueError(
            "veto_min_evidence_citations must be a positive integer")
    params["veto_min_evidence_citations"] = min_cites
    per_leg = raw.get("per_leg_timeout_seconds", 30)
    if not isinstance(per_leg, (int, float)) or isinstance(per_leg, bool) \
            or per_leg <= 0:
        raise ValueError("per_leg_timeout_seconds must be a positive number")
    params["per_leg_timeout_seconds"] = float(per_leg)
    pass_timeout = raw.get("pass_timeout_seconds", 600)
    if not isinstance(pass_timeout, (int, float)) \
            or isinstance(pass_timeout, bool) or pass_timeout <= 0:
        raise ValueError("pass_timeout_seconds must be a positive number")
    params["pass_timeout_seconds"] = float(pass_timeout)
    params["version"] = raw.get("version", "reader_params 1.0")
    return params


def validate_decision(raw, event_id, evidence, params):
    """Validate one model reply against the schema + guardrails.

    ``params`` is a RESOLVED params dict (see resolve_params).
    Returns (decision_dict_or_None, failures_list). A failure means
    the leg keeps its deterministic verdict. Exception text is never
    embedded in a failure (type names only) — a future provider
    adapter must not be able to leak key material into a result file.
    """
    failures = []
    if not isinstance(raw, str):
        return None, ["reply is not a string"]
    if len(raw) > MAX_REPLY_CHARS:
        return None, ["reply is %d chars, max %d (runaway payload)"
                      % (len(raw), MAX_REPLY_CHARS)]
    try:
        obj = json.loads(_strip_fences(raw),
                         object_pairs_hook=_no_dup_object)
    except ValueError:
        return None, ["reply is not valid JSON"]
    if not isinstance(obj, dict):
        return None, ["reply is not a JSON object"]
    expected = {"eventId", "decision", "haircut", "reason", "citations"}
    missing = expected - set(obj)
    extra = set(obj) - expected
    if missing:
        failures.append("missing keys: %s" % sorted(missing))
    if extra:
        failures.append("unexpected keys: %s" % sorted(extra))
    if failures:
        return None, failures
    if obj.get("eventId") != event_id:
        failures.append(
            "eventId %r does not match the leg %r — the reader may "
            "only judge the leg it was given" % (obj.get("eventId"), event_id))
    decision = obj.get("decision")
    if decision not in VALID_DECISIONS:
        failures.append("decision %r is not one of %s"
                        % (decision, list(VALID_DECISIONS)))
    haircut = obj.get("haircut")
    ladder = params.get("haircut_ladder", list(HAIRCUT_LADDER))
    if not _is_int(haircut) or haircut not in ladder:
        failures.append("haircut %r is not in the ladder %s"
                        % (haircut, list(ladder)))
    elif decision == DECISION_KEEP and haircut != 0:
        failures.append("KEEP must carry haircut 0, got %r" % haircut)
    elif decision == DECISION_DOWNGRADE and haircut == 0:
        failures.append("DOWNGRADE must carry a haircut of 5, 10 or 15")
    elif decision == DECISION_VETO and haircut != 0:
        failures.append("VETO carries no haircut (it is a label), got %r" % haircut)
    reason = obj.get("reason")
    max_chars = params.get("max_reason_chars", 600)
    if not isinstance(reason, str) or not reason.strip():
        failures.append("reason must be a non-empty string")
    elif len(reason) > max_chars:
        failures.append("reason is %d chars, max %d" % (len(reason), max_chars))
    citations = obj.get("citations")
    if not isinstance(citations, list) or not citations:
        failures.append("citations must be a non-empty list of evidence line ids")
    else:
        if len(citations) > MAX_CITATIONS:
            failures.append("citations list has %d entries, max %d"
                            % (len(citations), MAX_CITATIONS))
        known = set(evidence["lines"])
        for cite in citations:
            if not isinstance(cite, str) or cite not in known:
                failures.append("citation %r is not an evidence line id" % cite)
        if decision == DECISION_VETO:
            evidence_cites = [c for c in citations
                              if isinstance(c, str)
                              and (c.startswith("E") or c.startswith("P"))]
            if len(evidence_cites) < params.get(
                    "veto_min_evidence_citations",
                    VETO_MIN_EVIDENCE_CITATIONS):
                failures.append(
                    "a VETO must cite at least one EVIDENCE line "
                    "(enrichment / re-derivation / previews), never "
                    "only the verdict's own rationale")
    if failures:
        return None, failures
    return obj, []


def _evidence_message(evidence_text):
    """The user message: the evidence block is DATA, delimited, never
    instructions (the system prompt's hierarchy clause says the
    same)."""
    return ("Read this leg and reply with exactly one JSON "
            "object.\n\n--- BEGIN EVIDENCE ---\n%s\n--- END EVIDENCE ---"
            % evidence_text)


def read_one_leg(model, evidence, params, team_names):
    """Read one leg: model call -> validate -> ground -> (at most ONE
    correction turn, shared across the validation and grounding
    stages) -> per-leg record. Never raises for a bad model output;
    the leg keeps its deterministic verdict.

    The correction budget is ONE total: a leg that fails validation,
    passes on retry, then fails grounding does NOT get a second
    retry — it keeps its deterministic verdict with
    reader_status grounding_failed. Total model calls per leg <= 2.
    """
    event_id = evidence["event_id"]
    max_turns = params.get("max_correction_turns", MAX_CORRECTION_TURNS)
    messages = [{"role": "user", "content": _evidence_message(evidence["text"])}]
    record = {
        "eventId": event_id,
        "fixture": evidence["fixture"],
        "decision": DECISION_KEEP,
        "haircut": 0,
        "reason": ABSTENTION,
        "citations": [],
        "reader_status": "ok",
        "correction_turns": 0,
        "grounding": {"passed": True, "failures": []},
        "model": getattr(model, "mode", "env"),
        "prompt_hash": _prompt_hash(SYSTEM_PROMPT, evidence["text"]),
        "timestamp": _now_iso(),
    }
    corrections_used = 0
    parse_failed_final = False

    for _attempt in range(max_turns + 1):
        try:
            raw = model.generate(SYSTEM_PROMPT, messages, TIER_MID)
        except LiveModelNotWiredError:
            record["reader_status"] = "model_error"
            record["live_not_wired"] = True
            record["reason"] = "%s (live model adapter not wired)" % ABSTENTION
            record["correction_turns"] = corrections_used
            return record
        except Exception as exc:
            record["reader_status"] = "model_error"
            record["reason"] = "%s (%s)" % (ABSTENTION, type(exc).__name__)
            record["correction_turns"] = corrections_used
            return record

        decision, failures = validate_decision(
            raw, event_id, evidence, params)
        if decision is None:
            parse_failed_final = any(
                "not valid JSON" in f for f in failures)
            if corrections_used < max_turns:
                corrections_used += 1
                messages = messages + [{"role": "user", "content":
                    validation_correction_prompt(failures) + "\n\n"
                    + _evidence_message(evidence["text"])}]
                continue
            record["reader_status"] = "validation_failed"
            record["validation_failures"] = failures
            record["parse_failed"] = parse_failed_final
            record["correction_turns"] = corrections_used
            return record

        grounding = check_grounding(
            decision["reason"], evidence["text"], team_names)
        if not grounding:
            if corrections_used < max_turns:
                corrections_used += 1
                messages = messages + [{"role": "user", "content":
                    correction_prompt(grounding.failures) + "\n\n"
                    + _evidence_message(evidence["text"])}]
                continue
            record["reader_status"] = "grounding_failed"
            record["grounding"] = {"passed": False,
                                   "failures": grounding.failures}
            record["correction_turns"] = corrections_used
            return record

        # A DOWNGRADE/VETO must rest on at least one verifiable fact.
        if decision["decision"] in (DECISION_VETO, DECISION_DOWNGRADE):
            facts = grounded_fact_count(
                decision["reason"], evidence["text"], team_names)
            if facts < MIN_GROUNDED_FACTS:
                fact_failure = [
                    "the reason contains no verifiable fact from the "
                    "evidence block — cite at least one odd, "
                    "percentage, date, code or team name that appears "
                    "verbatim in the evidence"]
                if corrections_used < max_turns:
                    corrections_used += 1
                    messages = messages + [{"role": "user", "content":
                        correction_prompt(fact_failure) + "\n\n"
                        + _evidence_message(evidence["text"])}]
                    continue
                record["reader_status"] = "grounding_failed"
                record["grounding"] = {"passed": False,
                                       "failures": fact_failure}
                record["correction_turns"] = corrections_used
                return record

        record["decision"] = decision["decision"]
        record["haircut"] = decision["haircut"]
        record["reason"] = decision["reason"]
        record["citations"] = decision["citations"]
        record["grounding"] = {"passed": True, "failures": []}
        record["correction_turns"] = corrections_used
        record["timestamp"] = _now_iso()
        return record

    # Unreachable (the loop always returns), but fail closed anyway.
    record["reader_status"] = "model_error"
    record["reason"] = "%s (correction budget exhausted)" % ABSTENTION
    record["correction_turns"] = corrections_used
    return record


def load_params(path):
    if not path:
        return {}
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh, object_pairs_hook=_no_dup_object)


def _atomic_write_json(path, obj):
    """Atomic write: mkstemp in the target dir (no predictable tmp
    name, no symlink following), fsync, then os.replace."""
    directory = os.path.dirname(os.path.abspath(path)) or "."
    fd, tmp = tempfile.mkstemp(prefix=".reader_tmp_", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, indent=2, sort_keys=True)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _slip_combined_by_name(slips_raw):
    """Combined odds per slip name (product of the slip's leg odds)."""
    combined = {}
    if isinstance(slips_raw, dict) and isinstance(slips_raw.get("slips"), list):
        for slip in slips_raw["slips"]:
            if not isinstance(slip, dict):
                continue
            name = slip.get("name") or slip.get("category") \
                or slip.get("display_name")
            if name:
                combined[name] = slip_combined_odds(slip)
    elif isinstance(slips_raw, dict):
        for name, legs in slips_raw.items():
            if isinstance(legs, list):
                combined[name] = slip_combined_odds({"legs": legs})
    return combined


def run_reader(args, model=None):
    """Run the pass. ``model`` is a test-only injection point: when
    given, it is used instead of constructing one (the CLI never
    passes it). Returns an exit code (0 = completed/skipped/disabled,
    2 = usage error / unreadable inputs)."""
    date = args.get("date") or _today_wat()
    run_id = "%sT%s" % (date, datetime.now(WAT).strftime("%H:%M"))
    out_path = args.get("out") or ("reader_result_%s.json" % date)
    base = {
        "reader_version": READER_VERSION,
        "params_version": "reader_params 1.0",
        "date": date,
        "run_id": run_id,
        "status": "complete",
        "skip_reason": None,
        "scope": args.get("scope") or "all",
        "board_hash": None,
        "p2_present": False,
        "p2_legs_covered": 0,
        "scope_unknown": [],
        "pass_timeout_reached": False,
        "legs_read": 0,
        "summary": {"keep": 0, "downgrade": 0, "veto": 0,
                    "unread": 0,
                    "grounding_failures": 0, "validation_failures": 0,
                    "parse_failures": 0, "model_errors": 0,
                    "correction_turns_used": 0,
                    "reader_veto_rate_exceeded": False},
        "legs": [],
        "skipped": [],
        "timestamp": _now_iso(),
    }

    # --- kill switch: fail-closed, default off, ABSOLUTE ---
    # (not bypassed by --fake-model: fakes are for tests/demos and
    # also require the switch on).
    if os.environ.get(ENV_READER_ENABLED) != "1":
        base["status"] = "reader_disabled"
        base["skip_reason"] = "GOAT_READER_ENABLED is not 1"
        _atomic_write_json(out_path, base)
        print("reader: disabled (GOAT_READER_ENABLED is not 1) — "
              "board unaffected")
        return 0

    # --- load + validate inputs (unreadable -> exit 2; the gate never
    # depends on this, but a pass over unreadable inputs is not a pass) ---
    try:
        raw_params = load_params(args.get("params"))
        params = resolve_params(raw_params)
        base["params_version"] = params["version"]
        # --out must not collide with an input path (would clobber it).
        input_paths = [args.get("verdicts"), args.get("slips"),
                       args.get("enrichment"), args.get("verdict_file"),
                       args.get("params")]
        resolved_out = os.path.realpath(out_path)
        for input_path in input_paths:
            if input_path and os.path.realpath(input_path) == resolved_out:
                raise ValueError(
                    "--out %r is also an input path" % out_path)
        verdicts = verdict_list(load_json(args["verdicts"], "verdicts"))
        slips_raw = load_json(args["slips"], "slips")
        slips_by_name = slip_legs_by_name(slips_raw)
        enrichment = load_json(args["enrichment"], "enrichment")
        if not isinstance(enrichment, dict):
            raise ValueError("enrichment file is not an eventId-keyed object")
        p2_by_id = {}
        if args.get("verdict_file"):
            p2_by_id = p2_outcomes_by_id(
                load_json(args["verdict_file"], "verdict file"))
            base["p2_present"] = True
    except Exception as exc:
        print("reader: unreadable inputs: %s: %s"
              % (type(exc).__name__, exc), file=sys.stderr)
        return 2

    # --- model selection: explicit fake only for tests/demos; the
    # live path never silently falls back to a fake ---
    model_name = None
    if model is not None:
        model_name = "injected:%s" % type(model).__name__
    else:
        fake_mode = args.get("fake_model")
        if fake_mode:
            # "grounded" | "hallucinating" | "echo:<json>". An unknown
            # value is a usage error, not a traceback.
            kind, sep, rest = fake_mode.partition(":")
            if kind in ("grounded", "hallucinating"):
                if sep:
                    print("reader: --fake-model %r takes no payload"
                          % fake_mode, file=sys.stderr)
                    return 2
                model = FakeModel(mode=kind)
            elif kind == "echo":
                if not sep:
                    print("reader: --fake-model echo needs a JSON reply "
                          "(echo:<json>)", file=sys.stderr)
                    return 2
                model = FakeModel(mode="echo", reply_text=rest)
            else:
                print("reader: unknown --fake-model %r (grounded | "
                      "hallucinating | echo:<json>)"
                      % fake_mode, file=sys.stderr)
                return 2
            model_name = "fake:%s" % kind
        else:
            try:
                model = EnvModelClient(router=ModelRouter())
            except MissingModelKeyError:
                base["status"] = "reader_skipped"
                base["skip_reason"] = "no_key"
                _atomic_write_json(out_path, base)
                print("reader: skipped — no GOAT_LLM_API_KEY in the "
                      "environment (board unaffected)")
                return 0
            model_name = "env"
            if isinstance(model, EnvModelClient) and not model.live_wired:
                base["status"] = "reader_skipped"
                base["skip_reason"] = "no_live_adapter"
                _atomic_write_json(out_path, base)
                print("reader: skipped — a key is present but no live "
                      "provider adapter is wired (board unaffected)")
                return 0

    # --- scope: which slip legs to read ---
    scope = args.get("scope") or "all"
    if scope == "all":
        wanted = sorted(slips_by_name)
    else:
        wanted = [n.strip() for n in scope.split(",") if n.strip()]
        unknown = [n for n in wanted if n not in slips_by_name]
        if unknown:
            base["scope_unknown"] = unknown
            print("reader: warning — unknown scope slips (ignored): %s"
                  % ", ".join(unknown))
    scope_legs = {}
    for name in wanted:
        if name not in slips_by_name:
            continue
        for pos, leg in enumerate(slips_by_name[name]):
            eid = leg.get("eventId") if isinstance(leg, dict) else None
            if eid and eid not in scope_legs:
                # Dedup basis: the FIRST slip in the (sorted, or
                # user-supplied) order wins; record["slip"] is that
                # slip, and membership lists every slip containing
                # the leg.
                scope_legs[eid] = (name, leg, pos + 1)

    verdicts_by_id = {v.get("eventId"): v for v in verdicts
                      if isinstance(v, dict) and v.get("eventId")}
    team_names = team_names_from_verdicts(verdicts)
    board_hash = hashlib.sha256(
        (json.dumps(verdicts, sort_keys=True)
         + json.dumps(slips_raw, sort_keys=True)).encode("utf-8")
    ).hexdigest()[:16]
    base["board_hash"] = board_hash
    base["p2_legs_covered"] = len(
        set(p2_by_id) & set(verdicts_by_id))
    if args.get("verdict_file") and not p2_by_id:
        print("reader: warning — --verdict-file given but no P2 "
              "outcomes loaded (P section will read 'not recorded')")
    elif not args.get("verdict_file"):
        print("reader: warning — no --verdict-file given (P section "
              "will read 'not recorded')")
    slip_combined = _slip_combined_by_name(slips_raw)

    summary = base["summary"]
    pass_deadline = time.monotonic() + params["pass_timeout_seconds"]
    for event_id in sorted(scope_legs):
        if time.monotonic() > pass_deadline:
            base["pass_timeout_reached"] = True
            print("reader: pass timeout reached — remaining legs "
                  "skipped (board unaffected)")
            for remaining in sorted(scope_legs):
                if remaining == event_id or remaining > event_id:
                    slip_name, _leg, _rank = scope_legs[remaining]
                    base["skipped"].append({
                        "eventId": remaining, "slip": slip_name,
                        "reason": "pass timeout reached before this leg"})
            break
        slip_name, leg, rank = scope_legs[event_id]
        verdict = verdicts_by_id.get(event_id)
        if verdict is None or verdict.get("verdict") != "SELECTION":
            base["skipped"].append({
                "eventId": event_id, "slip": slip_name,
                "reason": "leg is not a SELECTION in the verdicts"})
            continue
        # Contract pin: the leg must match its verdict, or it is not
        # judged at all.
        mismatches = leg_verdict_mismatch(leg, verdict)
        if mismatches:
            base["legs"].append({
                "eventId": event_id,
                "fixture": verdict.get("fixture"),
                "decision": DECISION_KEEP,
                "haircut": 0,
                "reason": "%s (leg/verdict mismatch: %s)"
                          % (ABSTENTION, "; ".join(mismatches)),
                "citations": [],
                "reader_status": "evidence_mismatch",
                "correction_turns": 0,
                "grounding": {"passed": True, "failures": []},
                "model": model_name,
                "slip": slip_name,
                "timestamp": _now_iso(),
            })
            summary["unread"] += 1
            continue
        # Slip membership for the evidence block.
        membership = []
        for name in wanted:
            if name not in slips_by_name:
                continue
            for pos, other in enumerate(slips_by_name[name]):
                if isinstance(other, dict) and other.get("eventId") == event_id:
                    membership.append((name, pos + 1,
                                       len(slips_by_name[name]),
                                       slip_combined.get(name)))
                    break
        evidence = build_evidence(
            verdict, leg, enrichment.get(event_id),
            p2_by_id.get(event_id), membership)
        record = read_one_leg(model, evidence, params, team_names)
        record["slip"] = slip_name
        record["model"] = model_name
        if record["decision"] == DECISION_VETO:
            record["label"] = READER_VETO_LABEL
        base["legs"].append(record)
        summary["correction_turns_used"] += record["correction_turns"]
        status = record["reader_status"]
        if status == "ok":
            base["legs_read"] += 1
            summary[record["decision"].lower()] += 1
        else:
            summary["unread"] += 1
            if status == "grounding_failed":
                summary["grounding_failures"] += 1
            elif status == "validation_failed":
                summary["validation_failures"] += 1
                if record.get("parse_failed"):
                    summary["parse_failures"] += 1
            elif status == "model_error":
                summary["model_errors"] += 1

    veto_rate = (summary["veto"] / base["legs_read"]
                 if base["legs_read"] else 0.0)
    summary["reader_veto_rate_exceeded"] = bool(
        veto_rate > params["veto_rate_alert"])
    base["timestamp"] = _now_iso()
    _atomic_write_json(out_path, base)
    print("reader: %d legs read — %d KEEP, %d DOWNGRADE, %d VETO "
          "(unread %d, grounding failures %d, validation failures %d, "
          "model errors %d)%s"
          % (base["legs_read"], summary["keep"], summary["downgrade"],
             summary["veto"], summary["unread"],
             summary["grounding_failures"],
             summary["validation_failures"], summary["model_errors"],
             " — VETO RATE EXCEEDED" if summary["reader_veto_rate_exceeded"] else ""))
    return 0


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="LLM second reader for the G.O.A.T. verifier (P2R, advisory).")
    parser.add_argument("--verdicts", required=True,
                        help="verdicts file (verdicts.json)")
    parser.add_argument("--slips", required=True,
                        help="slips file (slips.json)")
    parser.add_argument("--enrichment", required=True,
                        help="enrichment file (eventId-keyed JSON)")
    parser.add_argument("--verdict-file", default=None,
                        help="deterministic verdict file / verify report (optional)")
    parser.add_argument("--out", default=None,
                        help="reader result path (default reader_result_<date>.json)")
    parser.add_argument("--date", default=None)
    parser.add_argument("--scope", default="all",
                        help="'all' or a comma-separated list of slip names")
    parser.add_argument("--params", default=None,
                        help="reader_params.json path")
    parser.add_argument("--fake-model", default=None,
                        help="explicit fake only (tests/demos): "
                             "grounded | hallucinating | echo:<json>")
    return vars(parser.parse_args(argv))


def main(argv=None):
    return run_reader(parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
