"""Phase 6 advisor — Muse Spark via Muse tokens, $0, flag OFF.

Transport: Muse agent bridge. The pipeline agent (Muse Spark,
already running on Muse tokens) answers advisory requests; no API
key, no paid call, no secret anywhere. Two modes:

- FileBridgeAdvisor: writes one request JSON per pick into a bridge
  directory and reads the matching response JSON the Muse agent
  produced. Missing/late/malformed response -> raises AdvisorUnavailable
  and llm_check records "did not run" (fail-open, pick stands).
- CallableAdvisor: wraps any in-process callable (tests, trial).

Advisory only: this module never writes verdicts. llm_check decides:
modify taken only if every cited fact verifies AND target is in the
engine priced pool. Trust gate (llm_grading): trusted only when
calibrated-edge delta AND CLV delta of taken modifies are both
positive and computable; otherwise not_trusted/insufficient_data.

Token accounting: counts only (never prompt content in logs beyond
the bridge files themselves). Estimator ~4 chars/token, labelled
estimate; bridge responses may carry measured counts from the agent.
"""
import json
import os
import re

ADVISOR_ENV = "GOAT_PHASE6_ADVISOR"          # unset/off | filebridge
BRIDGE_DIR_ENV = "GOAT_PHASE6_BRIDGE_DIR"
MODEL_LABEL = "Muse Spark via Muse tokens ($0)"


class AdvisorUnavailable(Exception):
    pass


def estimate_tokens(text):
    return max(1, (len(text or "") + 3) // 4)


PROMPT_TEMPLATE = """You are an advisory checker for one football pick. Advice only.
Reply with ONLY one JSON object, no prose:
{"verdict":"keep"|"modify","market":str|null,"outcome":str|null,
 "facts":[{"claim":str,"field":str,"value":number|str}]}
Rules: never invent data; cite facts only from the evidence fields
given (value_edge, confidence, implied_prob, raw_prob, odds, p_win,
p_draw, previews_found, mu_home, mu_away, mu_total, mu_corners,
story) with exact values; modify only to a market the evidence
supports; if unsure, keep.
Evidence: %s"""


def build_prompt(payload):
    return PROMPT_TEMPLATE % json.dumps(payload, sort_keys=True)


def parse_advisor_text(text):
    """Strict JSON object extraction; anything else -> unavailable."""
    if not isinstance(text, str) or not text.strip():
        raise AdvisorUnavailable("empty advisor response")
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise AdvisorUnavailable("no JSON object in advisor response")
    try:
        obj = json.loads(m.group(0))
    except ValueError:
        raise AdvisorUnavailable("advisor response is not valid JSON")
    if not isinstance(obj, dict):
        raise AdvisorUnavailable("advisor response is not an object")
    return obj


class FileBridgeAdvisor:
    """One request/response file pair per eventId in bridge_dir.

    Request:  <eventId>.request.json {model, prompt, payload,
              input_tokens_est}
    Response: <eventId>.response.json {recommendation|text,
              input_tokens?, output_tokens?} written by Muse agent.
    Usage accumulated in self.usage (counts only).
    """
    def __init__(self, bridge_dir):
        self.bridge_dir = bridge_dir
        self.usage = {"calls": 0, "input_tokens_est": 0,
                      "output_tokens_est": 0, "measured_calls": 0,
                      "input_tokens_measured": 0,
                      "output_tokens_measured": 0, "cost_usd": 0.0,
                      "model": MODEL_LABEL}

    def __call__(self, payload, timeout_s=None):
        eid = str(payload.get("eventId") or "unknown").replace("/", "_")
        os.makedirs(self.bridge_dir, exist_ok=True)
        prompt = build_prompt(payload)
        req = {"model": MODEL_LABEL, "eventId": payload.get("eventId"),
               "prompt": prompt, "payload": payload,
               "input_tokens_est": estimate_tokens(prompt)}
        with open(os.path.join(self.bridge_dir, eid + ".request.json"),
                  "w") as f:
            json.dump(req, f, indent=1, sort_keys=True)
        resp_path = os.path.join(self.bridge_dir, eid + ".response.json")
        if not os.path.exists(resp_path):
            raise AdvisorUnavailable("no bridge response yet")
        with open(resp_path) as f:
            resp = json.load(f)
        rec = resp.get("recommendation")
        if rec is None and resp.get("text") is not None:
            rec = parse_advisor_text(resp["text"])
        if not isinstance(rec, dict):
            raise AdvisorUnavailable("bridge response has no recommendation")
        self.usage["calls"] += 1
        self.usage["input_tokens_est"] += req["input_tokens_est"]
        self.usage["output_tokens_est"] += estimate_tokens(
            json.dumps(rec, sort_keys=True))
        if resp.get("input_tokens") is not None:
            self.usage["measured_calls"] += 1
            self.usage["input_tokens_measured"] += int(resp["input_tokens"])
            self.usage["output_tokens_measured"] += int(
                resp.get("output_tokens") or 0)
        return rec


def make_advisor_from_env(env=None):
    env = os.environ if env is None else env
    mode = (env.get(ADVISOR_ENV) or "").strip().lower()
    if mode in ("", "off", "none"):
        return None
    if mode == "filebridge":
        bridge = env.get(BRIDGE_DIR_ENV)
        if not bridge:
            return None
        return FileBridgeAdvisor(bridge)
    return None


def priced_pool_from_candidates(candidates_by_batch):
    """Adapt batch candidates -> {eventId: [priced candidate]} for
    llm_check.apply_llm_recommendation. Units: percent, matching
    verdict raw_prob/implied_prob/confidence/value_edge."""
    pool = {}
    for batch in (candidates_by_batch or {}).values():
        if not isinstance(batch, dict):
            continue
        for eid, rec in batch.items():
            cands = rec.get("cands") if isinstance(rec, dict) else None
            if not isinstance(cands, list):
                continue
            out = []
            for c in cands:
                if not isinstance(c, dict) or not c.get("market"):
                    continue
                score = c.get("score") or {}
                def pct(v):
                    return round(v * 100, 4) if isinstance(v, (int, float)) \
                        and v <= 1.5 else v
                out.append({
                    "market": c.get("market_name") or c.get("market"),
                    "outcome": c.get("outcome"),
                    "specifier": c.get("specifier"),
                    "market_id": c.get("market_id"),
                    "odds": c.get("odds"),
                    "value_edge": score.get("value_edge", c.get("edge")),
                    "confidence": score.get("conf"),
                    "raw_prob": pct(c.get("raw")),
                    "implied_prob": pct(c.get("imp")),
                })
            if out:
                pool[eid] = out
    return pool


def trust_verdict(edge_delta, clv_delta, taken_modifies):
    """Trust only if both deltas computable and positive."""
    if not taken_modifies or edge_delta is None or clv_delta is None:
        return "insufficient_data"
    return "trusted" if edge_delta > 0 and clv_delta > 0 \
        else "not_trusted"


SHADOW_ENV = "GOAT_PHASE6_SHADOW"  # 1 = record-only shadow week


def shadow_enabled(env=None):
    env = os.environ if env is None else env
    return str(env.get(SHADOW_ENV, "")).strip().lower() in ("1", "true", "yes")


def run_shadow(verdicts, advisor, candidates_by_event, out_path,
               run_date=None):
    """Phase 6 shadow week (Peter approve-all 11 Dec 2026): run the
    advisor on deep copies, log record-only rows, NEVER mutate the
    shipped verdicts. Evidence bar for any later flip: >=7 shadow
    days, trust gate (edge delta AND CLV delta positive, computable)
    on taken modifies. Fail-open: caller catches."""
    import copy
    from llm_check import FLAG_ENV, run_llm_checks
    copies = copy.deepcopy(verdicts)
    before = json.dumps(verdicts, sort_keys=True, default=str)
    old = os.environ.get(FLAG_ENV)
    os.environ[FLAG_ENV] = "1"
    try:
        summary = run_llm_checks(
            copies, advisor=advisor,
            candidates_by_event=candidates_by_event)
    finally:
        if old is None:
            os.environ.pop(FLAG_ENV, None)
        else:
            os.environ[FLAG_ENV] = old
    assert json.dumps(verdicts, sort_keys=True, default=str) == before
    rows = []
    for v in copies:
        rec = v.get("llm_check")
        if rec:
            rows.append({"record_only": True, "run_date": run_date,
                         "eventId": v.get("eventId"),
                         "market": v.get("market"),
                         "outcome": v.get("outcome"),
                         "llm_check": rec})
    with open(out_path, "a", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, sort_keys=True) + "\n")
    return {"rows": len(rows), "summary": summary, "record_only": True}
