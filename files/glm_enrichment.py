"""GLM enrichment verification, as joining plumbing only.

Peter approved on 21 December 2026 that GLM handles enrichment
through Google AI Mode, verifies acquired data from multiple sources
before acceptance, and enriches missing statistics data where
available, verified and fact-checked.

This module is joining plumbing around copied Oracle code. It never
rewrites Peter code and never disables any part of it. The copied
Google AI Mode and gap filling routes stay byte identical under
their hash manifest, and verify_copied_routes proves that by reading
the manifest hashes without changing any copied file.

A value is accepted only with named source agreement, meaning at
least two distinct named sources report the same value. Anything
else is recorded as unverified, conflicting, or missing, with zero
decision weight, and its candidate values travel only as provenance,
never as fact. Missing data stays honestly missing. Present data is
never overwritten by enrichment.

The GLM call itself runs through the Trinity router job class named
glm_enrichment_verification, with GLM as the default model and
deterministic fallback, behind mocked transport until the Token
Pass purchase is approved at wiring time. Nothing is bought and no
key is captured here. A model reply is never evidence on its own,
so acceptance is decided by the deterministic source agreement
check below, whether or not a model ran.
"""

import hashlib
import json
import os

# The named decision weight for one accepted enriched value. The
# weight matches the Google AI Mode family weight already named in
# the decision maker sources, so enrichment cannot quietly outweigh
# the family it joins. Unverified values carry zero weight.
ENRICHMENT_DECISION_WEIGHT = 0.05
ENRICHMENT_WEIGHT_NAME = "glm_enrichment_verified"

# The copied routes this plumbing joins around. They live in the
# imported Oracle tree and are read only here.
COPIED_ROUTE_FILES = (
    "tools/fetch_player_rates.py",
    "tools/verifier_web_evidence.py",
    "tools/xg_funnel.py",
)

# The terms risk, named plainly for Peter decision. Naming the risk
# never disables copied code on agent decision.
TERMS_RISK = {
    "exact_source": (
        "The copied Google AI Mode routes in the imported Oracle "
        "tree, namely tools/fetch_player_rates.py, "
        "tools/verifier_web_evidence.py, and tools/xg_funnel.py, "
        "which ask Google AI Mode through a browser page."),
    "exact_risk": (
        "Asking Google AI Mode through a browser page may breach "
        "Google terms for automated access and may meet bot checks, "
        "and model prose is not evidence, so an unverified model "
        "value could enter analysis as fact if acceptance did not "
        "require named source agreement."),
    "decision_owner": "Peter",
    "copied_code_disabled": False,
    "mitigation_in_this_change": (
        "Acceptance requires agreement from at least two distinct "
        "named sources. A single source value, a conflicting value, "
        "and a missing value all carry zero decision weight and "
        "never enter as fact."),
}


def _oracle_root(root=None):
    if root:
        return root
    override = os.environ.get("ORACLE_IMPORTED_ROOT")
    if override:
        return override
    return os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "oracle_imported")


def verify_copied_routes(root=None):
    """Check the copied routes against their hash manifest.

    Returns a list of faults in plain words. An empty list means
    every copied Google AI Mode and gap filling route file is byte
    identical to its manifest hash. This check only reads files. It
    never rewrites, repairs, or disables copied code.
    """
    root = _oracle_root(root)
    manifest_path = os.path.join(root, "MANIFEST.json")
    try:
        with open(manifest_path, encoding="utf-8") as handle:
            manifest = json.load(handle)
    except (OSError, ValueError) as err:
        return ["imported Oracle manifest cannot be read: %s" % err]
    recorded = manifest.get("files") or {}
    faults = []
    for relative in COPIED_ROUTE_FILES:
        expected = recorded.get(relative)
        if not expected:
            faults.append(
                "copied route %s is not named in the hash manifest"
                % relative)
            continue
        try:
            with open(os.path.join(root, relative), "rb") as handle:
                actual = hashlib.sha256(handle.read()).hexdigest()
        except OSError as err:
            faults.append(
                "copied route %s cannot be read: %s" % (relative, err))
            continue
        if actual != expected:
            faults.append(
                "copied route %s differs from its manifest hash, so "
                "it is not byte identical as imported" % relative)
    return faults


def _same_value(first, second):
    if isinstance(first, bool) or isinstance(second, bool):
        return first is second
    if isinstance(first, (int, float)) and isinstance(
            second, (int, float)):
        return abs(float(first) - float(second)) <= 1e-9
    return first == second


def verify_value(field, observations):
    """Verify one acquired or enriched value before acceptance.

    Observations are records naming their source, value, route, and
    retrieved time. The value is accepted only when at least two
    distinct named sources agree on it. The returned record always
    carries provenance, the source agreement state, and the named
    decision weight, which is zero unless the value is accepted.
    """
    rows = [row for row in (observations or [])
            if isinstance(row, dict) and row.get("source")
            and row.get("value") is not None]
    provenance = [{
        "source": row.get("source"),
        "value": row.get("value"),
        "route": row.get("route"),
        "retrieved_at": row.get("retrieved_at"),
    } for row in rows]
    record = {
        "field": field,
        "accepted": False,
        "value": None,
        "agreement_state": "missing",
        "decision_weight": 0.0,
        "decision_weight_name": ENRICHMENT_WEIGHT_NAME,
        "provenance": provenance,
        "candidate_values": [row["value"] for row in rows],
        "terms_risk": TERMS_RISK,
    }
    if not rows:
        return record
    agreeing_sources = []
    agreed_value = rows[0]["value"]
    for row in rows:
        if _same_value(row["value"], agreed_value):
            if row["source"] not in agreeing_sources:
                agreeing_sources.append(row["source"])
    distinct_sources = {row["source"] for row in rows}
    if len(agreeing_sources) >= 2 and len(distinct_sources) == len(
            agreeing_sources):
        record.update({
            "accepted": True,
            "value": agreed_value,
            "agreement_state": "multi_source_agreement",
            "decision_weight": ENRICHMENT_DECISION_WEIGHT,
            "agreeing_sources": agreeing_sources,
        })
        return record
    if len(distinct_sources) >= 2:
        record["agreement_state"] = "conflicting"
    else:
        record["agreement_state"] = "unverified"
    return record


def enrich_missing(existing, candidates, router=None):
    """Enrich missing statistics fields, and only missing fields.

    Existing present values are never overwritten. A missing field
    is filled only by a value that verify_value accepts. Every
    enriched or attempted field carries its verification record, so
    provenance, agreement state, and decision weight travel with
    the value. When a router is supplied, the GLM enrichment job is
    routed first through the glm_enrichment_verification job class
    behind mocked transport, and its honest routing record travels
    with the result. The deterministic agreement check decides
    acceptance either way, including on deterministic fallback.
    """
    values = dict(existing or {})
    records = {}
    routing = None
    if router is not None:
        routing = router.route({
            "job_type": "glm_enrichment_verification",
            "prompt": (
                "Verify acquired data from multiple sources before "
                "acceptance and enrich missing statistics data "
                "where available, verified and fact-checked."),
            "payload": {"fields": sorted((candidates or {}).keys())},
            "estimated_units": 10,
        })
    for field, observations in (candidates or {}).items():
        if values.get(field) is not None:
            continue
        record = verify_value(field, observations)
        records[field] = record
        values[field] = record["value"] if record["accepted"] else None
    return {"values": values, "records": records, "routing": routing,
            "terms_risk": TERMS_RISK}
