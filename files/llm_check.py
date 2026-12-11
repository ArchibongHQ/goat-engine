"""Phase 6 (story-first rebuild, 10 Dec 2026) — LLM check: design +
scaffolding ONLY. No live LLM call is wired here.

The LLM check (plan §8, decision 10 / Q5 layer 2) is a second pair
of eyes during the analysis. It reads ONE gated pick at a time with
its evidence (the story, the central number, the data sources, the
odds, the edge) and answers keep-or-modify — and if modify, which
market, with evidence-backed facts. Its word is ADVICE, not an order:
the engine decides, and only takes a modify when every cited fact
verifies against the engine's own data AND the recommended market is
one the engine itself priced (so the odds and edge come from the
engine's own pool, never from the LLM). The LLM does not set odds,
does not invent data, and never writes to the board directly.

What this module IS:
- the flag (GOAT_PHASE6_LLM_CHECK, default OFF) and the time-limit
  mechanism (per-call timeout + total budget, both configurable);
- the short-list rule (gated picks only — see select_short_list);
- the evidence payload builder (one pick at a time);
- the advisory application (apply_llm_recommendation): verify-all-
  facts, priced-pool-only, decline recorded with the reason;
- the verdict record fields (verdict["llm_check"]) and the step
  runner (run_llm_checks), called from merge_main.py after the final
  pick is settled and before verdicts.json is written;
- the board line renderer lives in build_report.py
  (render_llm_check_line), next to render_goal_verifier.

What this module is NOT (deliberately):
- there is NO advisor implementation here and NO live call. The
  advisor is a callable passed in by the caller; until Peter confirms
  the LLM and the approved connection, no caller passes one and every
  short-listed pick records "LLM check did not run". The real advisor
  (which LLM, which connection, how the key is read) is a follow-up
  job — see docs/phase6-llm-check-design.md. The advisor interface
  contract is in that design doc.
- no API key, token or password appears anywhere in this file, in
  logs, or in the record. An advisor failure is recorded by its
  exception TYPE only — never its message, which could carry a
  credential.
- the deterministic checks (Phase 5: re-derivation, evidence audit,
  gates) are untouched and stay LLM-free. This step reads the final
  pick; it never re-derives, never audits, never gates.

Flag OFF (default) = this step does nothing at all: run_llm_checks
returns immediately and the verdicts are byte-identical to base.
Flag ON with no advisor = every short-listed pick records status
"not_run" ("LLM check did not run"), and the run completes.
"""

import json
import os
import queue
import threading
import time

# ---------------------------------------------------------------- flag

FLAG_ENV = "GOAT_PHASE6_LLM_CHECK"

# Recommended limits (design doc §5; Peter confirms). Per-call: a short
# evidence prompt should answer in 2-5s; 20s is 4-10x headroom, and a
# slower call is cut before it can eat the board window. Total: at a
# typical 3s/call the ~90-130-call short list finishes in ~5-6 min;
# the budget caps the worst case and the rest record "did not run".
DEFAULT_PER_CALL_TIMEOUT_S = 20.0
DEFAULT_TOTAL_BUDGET_S = 600.0
PER_CALL_TIMEOUT_ENV = "GOAT_PHASE6_LLM_TIMEOUT_S"
TOTAL_BUDGET_ENV = "GOAT_PHASE6_LLM_BUDGET_S"

# The exact board text for any pick the check did not cover, whatever
# the reason (not configured, timed out, unavailable, unusable, budget
# exhausted). The board never silently pretends the check ran.
NOT_RUN_TEXT = "LLM check did not run"


def phase6_llm_check():
    """True when the Phase 6 LLM check step is live.

    Same flag pattern as phase2_story_first() / phase3_edge_gate():
    False (default) = today's behaviour exactly — the step does
    nothing and the verdicts are byte-identical. Set True ONLY via
    the GOAT_PHASE6_LLM_CHECK env var (1/true/yes), flipped after
    Peter confirms the LLM, the connection and the budget.
    """
    return os.environ.get(FLAG_ENV, "").strip().lower() in (
        "1", "true", "yes")


def _env_seconds(name, default):
    """An env-var number of seconds; invalid/missing/non-positive ->
    the default. Never raises (a bad env value must not fail a run)."""
    try:
        value = float(os.environ.get(name, ""))
    except (TypeError, ValueError):
        return default
    if value <= 0:
        return default
    return value


def per_call_timeout_s():
    """Per-call LLM timeout in seconds (default 20)."""
    return _env_seconds(PER_CALL_TIMEOUT_ENV, DEFAULT_PER_CALL_TIMEOUT_S)


def total_budget_s():
    """Total LLM-check budget per board in seconds (default 600)."""
    return _env_seconds(TOTAL_BUDGET_ENV, DEFAULT_TOTAL_BUDGET_S)


# ---------------------------------------------------------------- helpers

def _num(value, default=None):
    """A verdict number as a float. Verdict fields arrive as numbers
    in memory and as strings after a JSON round-trip; both are
    accepted. None/invalid -> default."""
    if value is None:
        return default
    if isinstance(value, bool):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _norm(text):
    """Market/outcome matching: stripped, lower-cased, or ''."""
    if not isinstance(text, str):
        return ""
    return " ".join(text.strip().lower().split())


# ---------------------------------------------------------------- short list

def select_short_list(verdicts):
    """The exact short list (plan §8 step 2): the gated picks from
    Phase 3 — nothing else.

    A pick is short-listed iff ALL of:
    (1) verdict == "SELECTION" (a shipped pick, not a No bet);
    (2) it passes the Phase 3 edge gate — calibrated edge
        (value_edge) strictly > 0, the same bar as
        goat_scoring.edge_gate_passes. No odds floor, no odds ceiling.
    (3) it is the FINAL pick after the merge-time story application
        (this step runs in merge_main.py, after the final pick is
        settled — so fall-through swaps and story binds are already
        reflected in the verdict).

    Measured size on the recorded boards: 131 picks (9 Dec 2026,
    142 fixtures) and 88 picks (10 Dec 2026, 100 fixtures). The
    short list is the whole gated board — about 90-130 LLM calls
    per board. Any narrowing (slip legs only, top-N by edge) is
    Peter's call, with the cost consequence in the design doc.

    Pure function — no flag read inside: the caller checks
    phase6_llm_check() first. Returns the short-listed verdict
    dicts in board order.
    """
    short = []
    for v in verdicts or []:
        if not isinstance(v, dict):
            continue
        if v.get("verdict") != "SELECTION":
            continue
        if _num(v.get("value_edge"), 0.0) <= 0.0:
            continue
        short.append(v)
    return short


# ---------------------------------------------------------------- evidence payload

def build_llm_check_input(verdict, story_verdict=None):
    """The evidence payload for ONE pick: everything the LLM check
    receives, nothing else. JSON-safe (plain strings/numbers/bools/
    lists) so it can be logged by shape and passed to an advisor
    unchanged.

    Fields: the fixture, the pick (market, outcome, line, odds,
    calibrated edge, confidence), the story (name + central numbers
    mu_home/mu_away/mu_total/mu_corners, or "not available" when the
    story verdict is absent), the rationale, and the data sources
    (previews found, thin-data flag, evaluated family names — names
    only, not the full per-family blobs, to keep the payload lean:
    ~2,000 input tokens per call by the design-doc estimate).

    The LLM receives this and NOTHING else: no other fixture, no
    slip, no board. It does not see odds it could set, and it is
    never handed a field the engine cannot verify later.
    """
    sv = story_verdict if isinstance(story_verdict, dict) else {}
    sel = sv.get("selection") if isinstance(sv.get("selection"), dict) else {}
    story = sv.get("story") or "not available"
    mu = {}
    for key in ("mu_home", "mu_away", "mu_total", "mu_corners"):
        value = _num(sv.get(key))
        if value is None:
            value = _num(sel.get(key))
        mu[key] = value
    evaluated = verdict.get("evaluated_families")
    families = []
    if isinstance(evaluated, dict):
        families = sorted(evaluated.keys())
    elif isinstance(evaluated, str):
        try:
            families = sorted(json.loads(evaluated).keys())
        except (TypeError, ValueError):
            families = []
    return {
        "eventId": verdict.get("eventId"),
        "fixture": "%s v %s" % (verdict.get("home") or "?",
                                verdict.get("away") or "?"),
        "league": verdict.get("league"),
        "kickoff_wat": verdict.get("kickoff_wat"),
        "market": verdict.get("market"),
        "outcome": verdict.get("outcome"),
        "line": verdict.get("specifier"),
        "odds": _num(verdict.get("odds")),
        "value_edge": _num(verdict.get("value_edge")),
        "confidence": _num(verdict.get("confidence")),
        "implied_prob": _num(verdict.get("implied_prob")),
        "raw_prob": _num(verdict.get("raw_prob")),
        "story": story,
        "mu_home": mu["mu_home"],
        "mu_away": mu["mu_away"],
        "mu_total": mu["mu_total"],
        "mu_corners": mu["mu_corners"],
        "rationale": verdict.get("rationale") or "",
        "data_sources": {
            "previews_found": _num(verdict.get("previews_found")),
            "thin_data": bool(verdict.get("thin_data")),
            "evaluated_families": families,
        },
    }


def build_evidence_for_verification(verdict, story_verdict=None):
    """The engine-known facts, for verifying an LLM recommendation:
    every numeric field the engine can check a cited fact against.
    A fact whose field is not in here cannot verify — and a modify
    citing it is declined (see apply_llm_recommendation)."""
    sv = story_verdict if isinstance(story_verdict, dict) else {}
    sel = sv.get("selection") if isinstance(sv.get("selection"), dict) else {}
    evidence = {}
    for key in ("value_edge", "confidence", "implied_prob", "raw_prob",
                "odds", "p_win", "p_draw", "previews_found"):
        value = _num(verdict.get(key))
        if value is not None:
            evidence[key] = value
    for key in ("mu_home", "mu_away", "mu_total", "mu_corners"):
        value = _num(sv.get(key))
        if value is None:
            value = _num(sel.get(key))
        if value is not None:
            evidence[key] = value
    if isinstance(sv.get("story"), str) and sv.get("story"):
        evidence["story"] = sv["story"]
    return evidence


# ---------------------------------------------------------------- facts

# A cited fact must match the engine's own number this closely to
# count as verified. Points/units: 0.05 is tighter than any rounding
# the engine prints (one decimal place), so a verified fact is a real
# match, not a near miss.
FACT_NUMERIC_TOLERANCE = 0.05


def default_verify_fact(fact, evidence):
    """True when one cited fact checks out against the engine's own
    evidence. fact: {"claim": str, "field": str, "value": number|str}.
    Numbers match within FACT_NUMERIC_TOLERANCE; strings match
    exactly (case-insensitive, whitespace-normalised). Unknown field,
    missing value, or a malformed fact -> False: unverifiable, never
    assumed true."""
    if not isinstance(fact, dict) or not isinstance(evidence, dict):
        return False
    field = fact.get("field")
    if not isinstance(field, str) or not field:
        return False
    if field not in evidence:
        return False
    claimed = fact.get("value")
    actual = evidence[field]
    if isinstance(claimed, bool) or isinstance(actual, bool):
        return False
    if isinstance(claimed, (int, float)) and isinstance(actual, (int, float)):
        return abs(float(claimed) - float(actual)) <= FACT_NUMERIC_TOLERANCE
    if isinstance(claimed, str) and isinstance(actual, str):
        return _norm(claimed) == _norm(actual)
    return False


# ---------------------------------------------------------------- recommendation

def parse_recommendation(raw):
    """Validate an advisor's return. Returns (recommendation, error):
    recommendation is {"verdict": "keep"|"modify", "market": str|None,
    "outcome": str|None, "facts": [fact, ...]} or None; error is a
    one-line reason or None. A modify MUST name a market and an
    outcome; facts MUST be a list (possibly empty). Anything else is
    unusable — the run records it and keeps the pick."""
    if not isinstance(raw, dict):
        return None, "advisor returned a non-object recommendation"
    verdict = raw.get("verdict")
    if verdict not in ("keep", "modify"):
        return None, "advisor verdict is not keep or modify"
    facts = raw.get("facts", [])
    if not isinstance(facts, list):
        return None, "advisor facts are not a list"
    for fact in facts:
        if not isinstance(fact, dict):
            return None, "advisor fact is not an object"
    if verdict == "keep":
        return {"verdict": "keep", "market": None, "outcome": None,
                "facts": facts}, None
    market = raw.get("market")
    outcome = raw.get("outcome")
    if not isinstance(market, str) or not market.strip():
        return None, "advisor modify names no market"
    if not isinstance(outcome, str) or not outcome.strip():
        return None, "advisor modify names no outcome"
    return {"verdict": "modify", "market": market.strip(),
            "outcome": outcome.strip(), "facts": facts}, None


def _new_record(status, reason=None):
    """A fresh verdict["llm_check"] record: JSON-safe, every field
    always present so the board renderer and the checklist can read
    it without guessing. status: ran | not_run | timed_out |
    unavailable | unusable."""
    return {
        "status": status,
        "reason": reason,
        "recommendation": None,
        "recommended_market": None,
        "recommended_outcome": None,
        "facts": [],
        "facts_verified": None,
        "unverifiable_facts": [],
        "decline_reason": None,
        "taken": None,
        "action": None,
        "changed_from": None,
    }


def apply_llm_recommendation(verdict, recommendation, candidates=None,
                             verify_fact=None, evidence=None):
    """Apply one parsed recommendation to one pick — the engine
    deciding, not the LLM ordering. Returns the record dict (the
    caller attaches it to the verdict as verdict["llm_check"]).

    Rules (design doc §3):
    - keep -> taken, action "kept". The pick is unchanged.
    - modify -> the engine takes it ONLY when (a) EVERY cited fact
      verifies against the engine's own evidence, and (b) the
      recommended (market, outcome) is one the engine itself priced
      (a candidate in `candidates`, each carrying market/outcome/
      odds/value_edge/confidence/raw_prob/implied_prob). The new
      odds/edge/confidence come from THAT candidate — the LLM never
      sets a number.
    - any fact unverifiable -> decline, action "kept", decline_reason
      names the unverifiable field(s). The pick is unchanged.
    - recommended market not in the priced pool -> decline, reason
      "recommended market not in the engine's priced pool". The LLM
      cannot invent a market the engine never priced.
    - no candidates supplied at all -> decline, reason "no priced
      pool supplied to re-price the recommended market".
    - a taken modify updates the verdict's market/outcome/market_id/
      specifier/odds/value_edge/confidence/raw_prob/implied_prob from
      the matching candidate, and records changed_from — the
      engine-alone pick in full (market, outcome, market_id,
      specifier, odds, value_edge, confidence, raw_prob,
      implied_prob), so the grading can build the engine-alone
      baseline after the verdict is overwritten.
      decision_reason is NOT rewritten here — the record and the
      board line carry the change (follow-up job's call).
    """
    verify = verify_fact or default_verify_fact
    ev = evidence if isinstance(evidence, dict) else {}
    record = _new_record("ran")
    record["recommendation"] = recommendation["verdict"]
    record["facts"] = list(recommendation.get("facts") or [])
    if recommendation["verdict"] == "keep":
        record["facts_verified"] = all(
            verify(f, ev) for f in record["facts"])
        if not record["facts_verified"]:
            record["unverifiable_facts"] = [
                f for f in record["facts"] if not verify(f, ev)]
        record["taken"] = True
        record["action"] = "kept"
        return record
    # modify
    record["recommended_market"] = recommendation["market"]
    record["recommended_outcome"] = recommendation["outcome"]
    unverifiable = [f for f in record["facts"] if not verify(f, ev)]
    record["unverifiable_facts"] = unverifiable
    record["facts_verified"] = not unverifiable
    if unverifiable:
        fields = ", ".join(
            str(f.get("field")) for f in unverifiable)
        record["decline_reason"] = (
            "fact(s) not verifiable against engine data: %s" % fields)
        record["taken"] = False
        record["action"] = "kept"
        return record
    if candidates is None:
        record["decline_reason"] = (
            "no priced pool supplied to re-price the recommended market")
        record["taken"] = False
        record["action"] = "kept"
        return record
    match = None
    for cand in candidates:
        if not isinstance(cand, dict):
            continue
        if (_norm(cand.get("market")) == _norm(recommendation["market"])
                and _norm(cand.get("outcome")) == _norm(recommendation["outcome"])):
            match = cand
            break
    if match is None:
        record["decline_reason"] = (
            "recommended market not in the engine's priced pool")
        record["taken"] = False
        record["action"] = "kept"
        return record
    record["changed_from"] = {
        # The engine-alone pick, in full: the grading (llm_grading.py)
        # needs the ORIGINAL pick to build the engine-alone baseline —
        # its calibrated edge for the edge delta, and its market /
        # outcome / odds (plus market_id / specifier, for the closing-
        # price match) for the baseline CLV. Market/outcome alone
        # would leave the baseline uncomputable after the verdict is
        # overwritten with the candidate's numbers below.
        "market": verdict.get("market"),
        "outcome": verdict.get("outcome"),
        "market_id": verdict.get("market_id"),
        "specifier": verdict.get("specifier"),
        "odds": _num(verdict.get("odds")),
        "value_edge": _num(verdict.get("value_edge")),
        "confidence": _num(verdict.get("confidence")),
        "raw_prob": _num(verdict.get("raw_prob")),
        "implied_prob": _num(verdict.get("implied_prob")),
    }
    verdict["market"] = match.get("market", verdict.get("market"))
    verdict["outcome"] = match.get("outcome", verdict.get("outcome"))
    # market_id / specifier follow the candidate too: without this
    # the verdict would carry the engine pick's market_id on the new
    # market (e.g. a 1X2 id on a Double Chance pick), and the CLV
    # match — which keys on market_id + specifier + outcome — would
    # never find the shipped pick's close. Only overwritten when the
    # candidate carries them.
    if match.get("market_id") is not None:
        verdict["market_id"] = match.get("market_id")
    if match.get("specifier") is not None:
        verdict["specifier"] = match.get("specifier")
    for key in ("odds", "value_edge", "confidence", "raw_prob",
                "implied_prob"):
        value = _num(match.get(key))
        if value is not None:
            verdict[key] = value
    record["taken"] = True
    record["action"] = "modified"
    return record


# ---------------------------------------------------------------- runner

def _call_with_timeout(fn, timeout_s):
    """Run fn() in a daemon thread. Returns (True, value) on success,
    (False, None) when the call exceeds timeout_s. An exception in
    fn is re-raised here for the caller to classify. The thread is a
    daemon: a hung LLM call can never stall the run or block process
    exit — the runner moves on and records the timeout."""
    box = queue.Queue(maxsize=1)

    def _run():
        try:
            box.put((True, fn()))
        except Exception as exc:  # noqa: BLE001 - re-raised by caller
            box.put((False, exc))

    thread = threading.Thread(target=_run, daemon=True)
    started = time.monotonic()
    thread.start()
    try:
        ok, value = box.get(timeout=timeout_s)
    except queue.Empty:
        return False, None
    # Deadline is wall-clock: under load this thread may wake after
    # the advisor finished late; a late result is still a timeout.
    if time.monotonic() - started > timeout_s:
        return False, None
    if not ok:
        raise value
    return True, value


def run_llm_checks(verdicts, story_verdicts=None, advisor=None,
                   verify_fact=None, candidates_by_event=None,
                   per_call_timeout_s=None, total_budget_s=None):
    """Run the LLM check over one board's short list.

    verdicts is mutated in place: each short-listed pick gains a
    verdict["llm_check"] record (see _new_record). Picks outside the
    short list are untouched. Returns a summary dict (counts + the
    limits used + elapsed seconds).

    Flag OFF -> returns immediately, verdicts untouched
    (byte-identical to base). Flag ON with advisor None -> every
    short-listed pick records status "not_run" (reason: not
    configured — no approved connection yet) and the run completes.
    Flag ON with an advisor -> one call per short-listed pick, each
    bounded by the per-call timeout; the whole step is bounded by
    the total budget — when it is spent, the remaining picks record
    "not_run" (reason: time budget exhausted) and the step stops.
    An advisor that raises, times out, or returns nothing usable is
    recorded per pick (unavailable / timed_out / unusable) and the
    run continues — the step never fails the board.

    advisor: callable(payload, timeout_s) -> recommendation dict.
    There is NO default advisor and NO live call in this module.
    candidates_by_event: {eventId: [candidate, ...]} — the engine's
    priced pool per fixture, used only to re-price a taken modify.
    None (the merge hook today) means every modify is declined with
    "no priced pool supplied" until the follow-up wires the pool.
    """
    started = time.monotonic()
    call_timeout = (DEFAULT_PER_CALL_TIMEOUT_S
                    if per_call_timeout_s is None else per_call_timeout_s)
    budget = (DEFAULT_TOTAL_BUDGET_S
              if total_budget_s is None else total_budget_s)
    summary = {
        "flag_on": phase6_llm_check(),
        "short_listed": 0,
        "ran": 0,
        "taken": 0,
        "declined": 0,
        "not_run": 0,
        "timed_out": 0,
        "unavailable": 0,
        "unusable": 0,
        "per_call_timeout_s": call_timeout,
        "total_budget_s": budget,
        "elapsed_s": 0.0,
    }
    if not summary["flag_on"]:
        summary["elapsed_s"] = time.monotonic() - started
        return summary
    short = select_short_list(verdicts)
    summary["short_listed"] = len(short)
    stories = story_verdicts if isinstance(story_verdicts, dict) else {}
    cands = candidates_by_event if isinstance(candidates_by_event, dict) else {}
    deadline = started + budget
    for verdict in short:
        eid = verdict.get("eventId")
        story = stories.get(eid) if isinstance(eid, str) else None
        if advisor is None:
            record = _new_record(
                "not_run",
                "LLM check is not configured (no approved connection)")
            verdict["llm_check"] = record
            summary["not_run"] += 1
            continue
        if time.monotonic() > deadline:
            record = _new_record("not_run", "time budget exhausted")
            verdict["llm_check"] = record
            summary["not_run"] += 1
            continue
        payload = build_llm_check_input(verdict, story)
        try:
            ok, raw = _call_with_timeout(
                lambda: advisor(payload, call_timeout), call_timeout)
        except Exception as exc:  # noqa: BLE001 - recorded by type only
            record = _new_record(
                "unavailable",
                "advisor failed (%s)" % type(exc).__name__)
            verdict["llm_check"] = record
            summary["unavailable"] += 1
            continue
        if not ok:
            record = _new_record(
                "timed_out",
                "advisor exceeded the %.0fs per-call limit" % call_timeout)
            verdict["llm_check"] = record
            summary["timed_out"] += 1
            continue
        parsed, error = parse_recommendation(raw)
        if parsed is None:
            record = _new_record("unusable", error)
            verdict["llm_check"] = record
            summary["unusable"] += 1
            continue
        evidence = build_evidence_for_verification(verdict, story)
        record = apply_llm_recommendation(
            verdict, parsed,
            candidates=cands.get(eid) if isinstance(eid, str) else None,
            verify_fact=verify_fact, evidence=evidence)
        verdict["llm_check"] = record
        summary["ran"] += 1
        if record.get("taken"):
            summary["taken"] += 1
        else:
            summary["declined"] += 1
    summary["elapsed_s"] = time.monotonic() - started
    return summary
