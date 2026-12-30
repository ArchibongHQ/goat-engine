#!/usr/bin/env python3
"""Consume a signed scored bundle and render the homepage proof section.

Every public number in the rendered section comes from the bundle.
There is no other input for a number: the schema is closed, so a
hand-entered extra value refuses the whole bundle, signed or not.
An unavailable metric prints "Not publicly available" and never a
zero. A synthetic bundle refuses unless the caller allows it by name,
so a test fixture can never reach a public page by accident.

Signing is HMAC-SHA256 over the canonical JSON of the bundle without
its signature field. The key comes from the caller, or from an
environment variable named on the command line. The key value is
never printed, logged, or rendered.
"""
import argparse
import hashlib
import hmac
import html
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

TOP_KEYS = {
    "schema_version", "synthetic", "bundle_id", "generated_at",
    "latest_scored_date", "scored_days", "target_days", "wins",
    "losses", "pushes", "metrics", "claims_evidence", "signature",
}
METRICS = ("hit_rate_pct", "claimed_confidence_pct", "mean_clv_pct")
LABELS = {
    "hit_rate_pct": "Hit rate",
    "claimed_confidence_pct": "Claimed confidence",
    "mean_clv_pct": "Mean closing line value",
}
DENOMINATOR_LABELS = {
    "hit_rate_pct": "decisive picks",
    "claimed_confidence_pct":
        "decisive picks with a signed claimed confidence",
    "mean_clv_pct": "picks with a closing price",
}
# Sanity bounds at the trust boundary. A count above a billion picks or
# days, or a mean closing line value beyond 1000 percent, is a malformed
# bundle, not a record. Bounding before any float conversion also keeps
# huge integers from crashing the refusal path.
MAX_COUNT = 1_000_000_000
VALUE_RANGES = {
    "hit_rate_pct": (0, 100),
    "claimed_confidence_pct": (0, 100),
    "mean_clv_pct": (-1000, 1000),
}
WAT = timezone(timedelta(hours=1))


class Refused(Exception):
    pass


def _canonical(data):
    payload = {k: v for k, v in data.items() if k != "signature"}
    return json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def sign(data, key):
    """Return the signature block for data. Test and producer helper."""
    return {"alg": "HMAC-SHA256",
            "value": hmac.new(key, _canonical(data),
                              hashlib.sha256).hexdigest()}


def parse_bundle_text(text):
    """Parse bundle JSON, refusing duplicate keys at any level."""
    def no_duplicates(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise Refused(f"duplicate key in bundle: {key}")
            obj[key] = value
        return obj
    def no_constants(name):
        raise Refused(f"non-finite constant in bundle: {name}")
    try:
        return json.loads(text, object_pairs_hook=no_duplicates,
                          parse_constant=no_constants)
    except Refused:
        raise
    except ValueError as exc:
        raise Refused(f"bundle is not readable JSON: {exc}")


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _check_metric(name, metric):
    if not isinstance(metric, dict):
        raise Refused(f"metric {name} is not an object")
    status = metric.get("status")
    if status == "available":
        if set(metric) != {"status", "value", "denominator"}:
            raise Refused(f"metric {name} has fields outside the schema")
        value = metric["value"]
        low, high = VALUE_RANGES[name]
        # Range first, by comparison only: a huge integer, NaN, or an
        # infinity fails the comparison without any float conversion.
        if (not isinstance(value, (int, float))
                or isinstance(value, bool) or not low <= value <= high
                or not math.isfinite(value)):
            raise Refused(
                f"metric {name} value is outside {low} to {high} percent")
        if (not _is_int(metric["denominator"])
                or not 0 < metric["denominator"] <= 2 * MAX_COUNT):
            raise Refused(f"metric {name} denominator is not a count")
    elif status == "unavailable":
        if set(metric) != {"status", "value", "denominator", "reason"}:
            raise Refused(f"metric {name} has fields outside the schema")
        if metric["value"] is not None or metric["denominator"] is not None:
            raise Refused(
                f"metric {name} is unavailable but carries a value")
        if metric["reason"] != "not publicly available":
            raise Refused(f"metric {name} reason is not the named reason")
    else:
        raise Refused(f"metric {name} status is not a named status")


def _validate_shape(data):
    """Check schema, counts, metrics, and denominator ties.

    Shared by load_bundle and render_section, so rendering an
    unvalidated bundle refuses instead of printing its numbers. The
    signature, synthetic gate, and freshness stay with load_bundle:
    the homepage wiring must still call load_bundle first and render
    only its result.
    """
    if not isinstance(data, dict):
        raise Refused("bundle is not a JSON object")
    if set(data) != TOP_KEYS:
        extra = sorted(set(data) - TOP_KEYS)
        missing = sorted(TOP_KEYS - set(data))
        raise Refused(
            f"bundle fields outside the schema: extra={extra} "
            f"missing={missing}")
    if not _is_int(data["schema_version"]) or data["schema_version"] != 1:
        raise Refused("schema_version is not 1")
    if not isinstance(data["synthetic"], bool):
        raise Refused("synthetic is not a boolean")
    if not isinstance(data["bundle_id"], str) or not data["bundle_id"].strip():
        raise Refused("bundle_id is missing")
    try:
        generated = datetime.fromisoformat(data["generated_at"])
    except (TypeError, ValueError):
        raise Refused("generated_at is unreadable")
    if generated.tzinfo is None:
        raise Refused("generated_at carries no timezone")
    try:
        scored_date = datetime.strptime(
            data["latest_scored_date"], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        raise Refused("latest_scored_date is unreadable")
    if scored_date > generated.astimezone(WAT).date():
        raise Refused("latest scored date is after the bundle date")
    for field in ("scored_days", "target_days", "wins", "losses", "pushes"):
        if not _is_int(data[field]) or not 0 <= data[field] <= MAX_COUNT:
            raise Refused(f"{field} is not a count")
    if data["target_days"] <= 0 or data["scored_days"] > data["target_days"]:
        raise Refused("scored days do not fit the target")
    metrics = data["metrics"]
    if not isinstance(metrics, dict) or set(metrics) != set(METRICS):
        raise Refused("metrics do not match the named set")
    for name in METRICS:
        _check_metric(name, metrics[name])
    decisive = data["wins"] + data["losses"]
    graded = decisive + data["pushes"]
    hit = metrics["hit_rate_pct"]
    if hit["status"] == "available":
        if decisive == 0 or hit["denominator"] != decisive:
            raise Refused("hit rate denominator is not wins plus losses")
        recomputed = data["wins"] * 100.0 / decisive
        if abs(recomputed - hit["value"]) > 0.05:
            raise Refused("hit rate does not recompute from wins and losses")
    claimed = metrics["claimed_confidence_pct"]
    if claimed["status"] == "available" \
            and claimed["denominator"] > decisive:
        raise Refused(
            "claimed confidence denominator is above wins plus losses")
    clv = metrics["mean_clv_pct"]
    if clv["status"] == "available" and clv["denominator"] > graded:
        raise Refused(
            "closing line value denominator is above graded picks")
    # Claims bars are enforced here, not trusted to the signer: an
    # available figure below its bar refuses the whole bundle.
    evidence = data["claims_evidence"]
    if not isinstance(evidence, dict) or set(evidence) != {
            "per_bin_min_resolved", "hit_rate_ci95_pct",
            "clv_coverage_pct", "clv_close_source"}:
        raise Refused("claims evidence fields outside the schema")
    per_bin = evidence["per_bin_min_resolved"]
    if not _is_int(per_bin) or not 0 <= per_bin <= MAX_COUNT:
        raise Refused("per-bin minimum is not a count")
    ci = evidence["hit_rate_ci95_pct"]
    if ci is not None:
        if (not isinstance(ci, list) or len(ci) != 2 or any(
                not isinstance(v, (int, float)) or isinstance(v, bool)
                or not math.isfinite(v) or not 0 <= v <= 100
                for v in ci) or ci[0] > ci[1]):
            raise Refused("hit rate confidence interval is malformed")
    coverage = evidence["clv_coverage_pct"]
    if coverage is not None and (
            not isinstance(coverage, (int, float))
            or isinstance(coverage, bool)
            or not math.isfinite(coverage)
            or not 0 <= coverage <= 100):
        raise Refused("closing line value coverage is malformed")
    if evidence["clv_close_source"] not in (None, "SportyBet close"):
        raise Refused("closing line value close source is not named")
    for name in ("hit_rate_pct", "claimed_confidence_pct"):
        if metrics[name]["status"] == "available":
            if data["scored_days"] < 30:
                raise Refused(
                    f"{name} available below 30 scored days")
            if per_bin < 300:
                raise Refused(
                    f"{name} available below 300 resolved per bin")
            if ci is None:
                raise Refused(
                    f"{name} available without a confidence interval")
    if hit["status"] == "available" and not ci[0] <= hit["value"] <= ci[1]:
        raise Refused("hit rate outside its confidence interval")
    # Evidence must tie to the bundle counts: ten bands each holding
    # at least the per-bin minimum cannot exceed decisive picks, and
    # CLV coverage recomputes from its denominator over graded picks.
    if per_bin * 10 > decisive:
        raise Refused(
            "per-bin minimum exceeds decisive picks across ten bands")
    if claimed["status"] == "available" \
            and claimed["denominator"] < per_bin * 10:
        raise Refused(
            "claimed confidence denominator is below ten bands "
            "at the per-bin minimum")
    if coverage is not None and clv["status"] == "available":
        recomputed_coverage = clv["denominator"] * 100.0 / graded
        if abs(recomputed_coverage - coverage) > 0.05:
            raise Refused(
                "closing line value coverage does not recompute "
                "from its denominator")
    if clv["status"] == "available":
        if coverage is None or coverage <= 80:
            raise Refused(
                "mean closing line value available at or below "
                "80 percent coverage")
        if evidence["clv_close_source"] != "SportyBet close":
            raise Refused(
                "mean closing line value available without the "
                "SportyBet close source")
    return generated


def load_bundle(data, key, now=None, max_age_hours=48,
                allow_synthetic=False):
    """Validate a signed scored bundle dict. Raise Refused on any fault."""
    generated = _validate_shape(data)
    if data["synthetic"] and not allow_synthetic:
        raise Refused("synthetic bundle refused on a public surface")
    sig = data["signature"]
    if (not isinstance(sig, dict) or set(sig) != {"alg", "value"}
            or sig.get("alg") != "HMAC-SHA256"
            or not isinstance(sig.get("value"), str)):
        raise Refused("signature block is missing or malformed")
    if not key:
        raise Refused("signing key is missing")
    try:
        expected = sign(data, key)["value"]
    except (ValueError, OverflowError):
        raise Refused("bundle cannot be canonicalised for signing")
    if not hmac.compare_digest(expected, sig["value"]):
        raise Refused("signature does not match the bundle bytes")
    now = now or datetime.now(WAT)
    if generated > now + timedelta(minutes=5):
        raise Refused("bundle is dated in the future")
    if now - generated > timedelta(hours=max_age_hours):
        raise Refused("bundle is stale")
    return data


def render_section(bundle):
    """Render the homepage proof section from a validated bundle only.

    Shape, counts, and denominator ties are rechecked here, so a
    hand-changed bundle refuses instead of rendering. Signature,
    synthetic gate, and freshness are load_bundle checks: wiring must
    call load_bundle first and render only its result.
    """
    _validate_shape(bundle)
    rows = []
    for name in METRICS:
        metric = bundle["metrics"][name]
        if metric["status"] == "available":
            rows.append(
                f"<li>{LABELS[name]}: {metric['value']:.1f} percent "
                f"over {metric['denominator']} "
                f"{DENOMINATOR_LABELS[name]}.</li>")
        else:
            rows.append(f"<li>{LABELS[name]}: Not publicly available.</li>")
    return (
        '<section id="scored-proof">\n'
        "<h2>Scored record</h2>\n"
        f"<p>Latest scored date: {html.escape(bundle['latest_scored_date'])}. "
        f"{bundle['scored_days']} of {bundle['target_days']} scored days. "
        f"{bundle['wins']} won, {bundle['losses']} lost, "
        f"{bundle['pushes']} push. Confidence is interim judgement until "
        "about 30 scored days. No proven edge is claimed.</p>\n"
        "<ul>\n" + "\n".join(rows) + "\n</ul>\n"
        "<p>Free Trial is simple: sign up, and the next day 3 odds "
        "code is sent to your dashboard one time only if you have never "
        "received it. It stays visible for 24 hours, then disappears.</p>\n"
        f"<p>Bundle {html.escape(bundle['bundle_id'])}, generated "
        f"{html.escape(bundle['generated_at'])}.</p>\n"
        '<p>18+. Bet responsibly. No pick is a guaranteed win. '
        '<a href="terms.html">Terms</a> '
        '<a href="privacy.html">Privacy</a> '
        '<a href="responsible.html">Responsible Betting</a> '
        '<a href="claims-policy.html">Claims and Proof Policy</a></p>\n'
        "</section>\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--key-env", required=True,
                        help="name of the environment variable holding "
                             "the signing key")
    parser.add_argument("--allow-synthetic", action="store_true")
    args = parser.parse_args(argv)
    key = os.environ.get(args.key_env, "").encode("utf-8")
    try:
        data = parse_bundle_text(
            Path(args.bundle).read_text(encoding="utf-8"))
        bundle = load_bundle(data, key=key,
                             allow_synthetic=args.allow_synthetic)
    except (OSError, ValueError, Refused) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    sys.stdout.write(render_section(bundle))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
