"""R12 promotion-bar registry loader/evaluator (14 Dec 2026).

Bars are pre-registered in promotion_bars.json, dated and hashed before any
shadow starts. Editing a bar without re-dating and re-hashing fails
``check_registry`` (and its test) — that is the point: bars cannot quietly
move after results arrive.

Default bar (R12): primary = paired Brier/log-loss vs devigged market on
all candidate rows, day-clustered CI upper bound < 0; >=7 scored days;
>=3,000 paired picks; family share <=35%. CLV is secondary (>=80% coverage,
tiers unpooled). ROI is reported with a CI and is never the gate.
Doctrine relaxation additionally needs the owner's explicit approval.
"""
import hashlib
import json
import math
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


def _finite(value):
    return isinstance(value, (int, float)) \
        and not isinstance(value, bool) and math.isfinite(value)


def _count(value, minimum):
    return _finite(value) and float(value).is_integer() \
        and value >= minimum


def evaluate(bar, result):
    """result: {days, paired_picks, paired_ci_upper, family_share,
    clv_coverage, clv_mean, population, owner_approved}. Returns
    (promotable, reasons).

    Slice F BLOCK fix (16 Dec 2026): bool/str/NaN/inf never pass and
    never crash; shares are in [0, 1]; counts are whole numbers;
    owner approval must be exactly True. Missing fails closed.

    R12 completion (20 Dec 2026): the audit bars promotion on a
    closing line value mean of at least zero beside the coverage
    bar, and on paired rows drawn from all candidate rows rather
    than booked legs only. A result that declares either field is
    now judged on it, so a negative mean or a booked-legs-only
    population can never pass by being recorded and ignored. A
    result that declares neither field keeps its previous
    behaviour, because older callers predate the fields."""
    if not isinstance(bar, dict) or not isinstance(result, dict):
        return (False, ["bar and result must be dicts"])
    reasons = []
    if not _count(result.get("days"), bar.get("min_days", 7)) \
            or not _finite(bar.get("min_days")):
        reasons.append(f"days {result.get('days')!r} < {bar.get('min_days')}")
    if not _count(result.get("paired_picks"),
                  bar.get("min_paired_picks", 3000)) \
            or not _finite(bar.get("min_paired_picks")):
        reasons.append(
            f"paired picks {result.get('paired_picks')!r} "
            f"< {bar.get('min_paired_picks')}")
    upper = result.get("paired_ci_upper")
    if not _finite(upper) or upper >= 0:
        reasons.append("primary paired Brier/log-loss CI upper bound must be < 0")
    share = result.get("family_share")
    cap = bar.get("max_family_share", 0.35)
    if not _finite(share) or not 0.0 <= share <= 1.0 \
            or not _finite(cap) or share > cap:
        reasons.append(f"family share {share!r} > {cap!r} or unrecorded")
    if bar.get("clv_secondary"):
        coverage = result.get("clv_coverage")
        if not _finite(coverage) or not 0.80 <= coverage <= 1.0:
            reasons.append("CLV secondary needs >=80% coverage (tiers unpooled)")
        if "clv_mean" in result:
            clv_mean = result.get("clv_mean")
            if not _finite(clv_mean) or clv_mean < 0:
                reasons.append(
                    "CLV secondary needs a mean of at least zero "
                    "beside its coverage bar")
    if "population" in result \
            and result.get("population") != "all_candidate_rows":
        reasons.append(
            "paired rows must come from all candidate rows, "
            "not booked legs only")
    if bar.get("doctrine_change") \
            and result.get("owner_approved") is not True:
        reasons.append("doctrine change needs explicit owner approval")
    return (not reasons, reasons)
