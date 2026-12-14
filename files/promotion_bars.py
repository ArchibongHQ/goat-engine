"""R12 promotion-bar registry loader/evaluator (14 Dec 2026).

Bars are pre-registered in promotion_bars.json, dated and hashed before any
shadow starts. Editing a bar without re-dating and re-hashing fails
``check_registry`` (and its test) — that is the point: bars cannot quietly
move after results arrive.

Default bar (R12): primary = paired Brier/log-loss vs devigged market on
all candidate rows, day-clustered CI upper bound < 0; >=28 scored days;
>=3,000 paired picks; family share <=35%. CLV is secondary (>=80% coverage,
tiers unpooled). ROI is reported with a CI and is never the gate.
Doctrine relaxation additionally needs the owner's explicit approval.
"""
import hashlib
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def registry_hash(registry):
    body = {k: v for k, v in registry.items() if k != "registry_hash"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def load(path=None):
    with open(path or os.path.join(HERE, "promotion_bars.json")) as f:
        return json.load(f)


def check_registry(registry=None):
    registry = registry or load()
    problems = []
    if registry.get("registry_hash") != registry_hash(registry):
        problems.append("registry_hash mismatch: bars edited without re-hash")
    if not registry.get("dated"):
        problems.append("registry is not dated")
    for bar in registry.get("bars", []):
        for field in ("id", "shadow", "primary_metric", "min_days",
                      "min_paired_picks", "dated"):
            if bar.get(field) is None or bar.get(field) == "":
                problems.append(f"bar {bar.get('id')}: {field} missing")
        if bar.get("roi_is_gate"):
            problems.append(f"bar {bar['id']}: ROI must never be the gate")
    return problems


def evaluate(bar, result):
    """result: {days, paired_picks, paired_ci_upper, family_share,
    clv_coverage, owner_approved}. Returns (promotable, reasons)."""
    reasons = []
    if result.get("days", 0) < bar["min_days"]:
        reasons.append(f"days {result.get('days', 0)} < {bar['min_days']}")
    if result.get("paired_picks", 0) < bar["min_paired_picks"]:
        reasons.append(
            f"paired picks {result.get('paired_picks', 0)} < {bar['min_paired_picks']}")
    if result.get("paired_ci_upper") is None or result["paired_ci_upper"] >= 0:
        reasons.append("primary paired Brier/log-loss CI upper bound must be < 0")
    if result.get("family_share", 0) > bar.get("max_family_share", 0.35):
        reasons.append(f"family share {result['family_share']:.0%} > "
                       f"{bar.get('max_family_share', 0.35):.0%}")
    if bar.get("clv_secondary") and (result.get("clv_coverage") or 0) < 0.80:
        reasons.append("CLV secondary needs >=80% coverage (tiers unpooled)")
    if bar.get("doctrine_change") and not result.get("owner_approved"):
        reasons.append("doctrine change needs explicit owner approval")
    return (not reasons, reasons)
