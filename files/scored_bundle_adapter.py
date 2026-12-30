#!/usr/bin/env python3
"""Adapt a producer scored bundle to the homepage consumer shape.

Two scored bundle shapes exist and neither reads the other:

- Producer shape (files/scored_bundle_producer.py, merged PR 1200):
  validator fields under calibration.*, a bundle_sha256 attestation,
  no total pushes, no HMAC signature. The historical scoring guard
  consumes this shape.
- Consumer shape (app/web-home/tools/scored_bundle_consumer.py):
  a closed top-level schema with wins, losses, pushes, metrics.*,
  claims_evidence and an HMAC-SHA256 signature. The homepage proof
  section consumes this shape and refuses anything else.

This adapter is the only bridge. It validates the producer bundle
with the guard validator first, then recomputes total pushes from
the real scores rows for every scored day (the one count the
producer shape does not carry) and cross-checks wins, losses,
headline and decisive picks against those rows. Any disagreement
refuses by name; no number is carried over on trust alone.

Metrics print available only above the same bars the consumer
enforces: hit rate and claimed confidence need 30 scored days, 300
resolved per confidence bin and a confidence interval; mean closing
line value needs coverage above 80 percent with the SportyBet close
source named and a denominator that fits the consumer graded count
(wins plus losses plus pushes; half grades sit outside it). Below a
bar the metric is unavailable with the named reason, never zero.
The generated_at timestamp is the producer timestamp unchanged, so
the consumer freshness gate still decides staleness; the adapter
never re-dates a bundle to make it look fresh.

Signing is the consumer HMAC over its canonical JSON. The key comes
from the caller, or from an environment variable named on the
command line, and is never printed or written.
"""
import argparse
import importlib.util
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import historical_scoring_guard as _guard  # noqa: E402
import scored_bundle_producer as _producer  # noqa: E402

UNAVAILABLE = {"status": "unavailable", "value": None,
               "denominator": None,
               "reason": "not publicly available"}


class AdapterRefusal(Exception):
    """A named refusal: no consumer bundle is emitted."""


def _load_consumer():
    """Load the homepage consumer by explicit path, never sys.path.

    Layouts: repo (files/ beside app/) and run folder copies that
    carry both trees. A missing consumer refuses by name instead of
    signing a shape nothing has proven it can read.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(here, "..", "app", "web-home", "tools",
                     "scored_bundle_consumer.py"),
        os.path.join(here, "scored_bundle_consumer.py"),
    ]
    named = os.environ.get("GOAT_SCORED_BUNDLE_CONSUMER_PATH")
    if named:
        candidates = [os.path.abspath(os.path.expanduser(named))]
    for path in candidates:
        path = os.path.normpath(path)
        if not os.path.isfile(path):
            continue
        spec = importlib.util.spec_from_file_location(
            "goat_scored_bundle_consumer", path)
        if spec is None or spec.loader is None:
            continue
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except Exception as exc:
            raise AdapterRefusal(
                "scored bundle consumer at %s failed to load: %s"
                % (path, exc))
        if not callable(getattr(module, "sign", None)):
            raise AdapterRefusal(
                "scored bundle consumer at %s has no sign" % path)
        return module
    raise AdapterRefusal(
        "scored bundle consumer unavailable: no "
        "scored_bundle_consumer.py at %s; refusing to sign a shape "
        "no consumer has proven" % ", ".join(candidates))


def _recompute_counts(tracker_path, runs_dir, latest_date):
    """Recompute day counts from real scores rows, or refuse.

    Scored dates are the tracker days plus the edition day, the same
    population the producer used. Returns totals including pushes.
    """
    if not os.path.isfile(tracker_path):
        raise AdapterRefusal(
            "missing calibration tracker at %s" % tracker_path)
    with open(tracker_path, "rb") as fh:
        tracker_raw = fh.read()
    try:
        tracker = json.loads(tracker_raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise AdapterRefusal("tracker does not parse: %s" % exc)
    entries = tracker.get("days")
    if not isinstance(entries, list) or not entries:
        raise AdapterRefusal("tracker carries no dated scored days")
    dates = []
    for entry in entries:
        if not isinstance(entry, dict) or not entry.get("date"):
            raise AdapterRefusal(
                "tracker carries a malformed day entry %r; refusing "
                "to undercount scored days" % (entry,))
        try:
            dates.append(_producer._check_date(entry["date"],
                                               "tracker date"))
        except _producer.ProducerRefusal as exc:
            raise AdapterRefusal(str(exc))
    if len(set(dates)) != len(dates):
        raise AdapterRefusal(
            "tracker carries a duplicate scored date; refusing to "
            "count one day twice")
    scored_dates = sorted(set(dates) | {latest_date})
    totals = {"scored_days": len(scored_dates), "wins": 0,
              "losses": 0, "pushes": 0, "headline": 0}
    for date_iso in scored_dates:
        try:
            doc, _raw = _producer._read_scores(runs_dir, date_iso)
            day = _producer._day_counts(date_iso, doc)
        except _producer.ProducerRefusal as exc:
            raise AdapterRefusal(str(exc))
        counts = day["counts"]
        totals["wins"] += counts["n_win"]
        totals["losses"] += counts["n_loss"]
        totals["pushes"] += counts["n_push"]
        totals["headline"] += counts["n"]
    totals["latest"] = scored_dates[-1]
    return totals


def _available(value, denominator):
    return {"status": "available", "value": float(value),
            "denominator": int(denominator)}


def adapt_bundle(producer_bundle, tracker_path, runs_dir, key):
    """Return a signed consumer bundle, or raise AdapterRefusal.

    producer_bundle is the parsed producer dict. Its bytes are
    revalidated by the guard validator, so a hand-edited bundle
    refuses here even before counts are recomputed.
    """
    if not key:
        raise AdapterRefusal(
            "signing key is missing; the consumer bundle is never "
            "emitted unsigned")
    if not isinstance(producer_bundle, dict):
        raise AdapterRefusal("producer bundle is not a JSON object")
    sr = _guard.load_scored_record()
    result = sr.validate_bundle(
        json.dumps(producer_bundle).encode("utf-8"))
    if result.get("exit") != 0:
        codes = [r.get("code") for r in result.get("refusals") or []]
        raise AdapterRefusal(
            "producer bundle refused by validator: %s"
            % (", ".join(c for c in codes if c) or "unknown refusal"))
    bundle = result.get("_bundle") or producer_bundle
    calibration = bundle["calibration"]
    latest = bundle["latest_scored_date"]

    totals = _recompute_counts(tracker_path, runs_dir, latest)
    checks = (
        ("scored_days", totals["scored_days"],
         calibration["scored_days"]),
        ("wins", totals["wins"], calibration["wins"]),
        ("losses", totals["losses"], calibration["losses"]),
        ("headline_picks", totals["headline"],
         calibration["headline_picks"]),
        ("decisive_picks", totals["wins"] + totals["losses"],
         calibration["decisive_picks"]),
    )
    for name, recomputed, claimed in checks:
        if recomputed != claimed:
            raise AdapterRefusal(
                "scores rows disagree with producer bundle on %s: "
                "rows %d, bundle %s; refusing both numbers"
                % (name, recomputed, claimed))
    if totals["latest"] != latest:
        raise AdapterRefusal(
            "scores rows disagree with producer bundle on latest "
            "scored date: rows end %s, bundle names %s"
            % (totals["latest"], latest))

    wins, losses, pushes = (totals["wins"], totals["losses"],
                            totals["pushes"])
    decisive = wins + losses
    graded = decisive + pushes
    scored_days = calibration["scored_days"]
    per_bin = calibration["per_bin_min_resolved"]
    ci = calibration.get("hit_rate_ci")
    ci_pct = ([float(ci["lower_pct"]), float(ci["upper_pct"])]
              if ci else None)
    rate_bar = scored_days >= 30 and per_bin >= 300 and ci_pct

    hit = (_available(calibration["hit_rate_pct"], decisive)
           if rate_bar and calibration.get("hit_rate_pct") is not None
           else dict(UNAVAILABLE))
    claimed = (
        _available(calibration["claimed_confidence_pct"],
                   calibration["claimed_confidence_n"])
        if rate_bar
        and calibration.get("claimed_confidence_pct") is not None
        and calibration["claimed_confidence_n"] > 0
        else dict(UNAVAILABLE))

    clv_n = calibration["clv_n"]
    clv_denominator = calibration["clv_denominator"]
    coverage_headline = (clv_n * 100.0 / clv_denominator
                         if clv_denominator else None)
    close_source = (bundle.get("claims_policy") or {}).get(
        "close_source")
    coverage_graded = (clv_n * 100.0 / graded if graded else None)
    # The producer bar measures coverage over headline picks; the
    # consumer recomputes it over graded picks and refuses a CLV
    # denominator above graded. Where the two denominators cannot
    # both prove the figure (half grades carry closes), the metric
    # prints unavailable instead of a number the consumer shape
    # cannot tie out.
    clv = (_available(calibration["mean_clv_pct"], clv_n)
           if calibration.get("mean_clv_pct") is not None
           and close_source == "SportyBet close"
           and coverage_headline is not None
           and coverage_headline > 80
           and clv_n <= graded
           and coverage_graded is not None and coverage_graded > 80
           else dict(UNAVAILABLE))
    coverage_evidence = (coverage_graded
                         if clv["status"] == "available"
                         else coverage_headline)

    consumer_bundle = {
        "schema_version": 1,
        "synthetic": False,
        "bundle_id": "scored-%s-%s" % (
            latest, str(bundle.get("bundle_sha256") or "")[:16]),
        "generated_at": bundle["generated_at_wat"],
        "latest_scored_date": latest,
        "scored_days": scored_days,
        "target_days": calibration["target_days"],
        "wins": wins,
        "losses": losses,
        "pushes": pushes,
        "metrics": {
            "hit_rate_pct": hit,
            "claimed_confidence_pct": claimed,
            "mean_clv_pct": clv,
        },
        "claims_evidence": {
            "per_bin_min_resolved": per_bin,
            "hit_rate_ci95_pct": ci_pct,
            "clv_coverage_pct": coverage_evidence,
            "clv_close_source": (close_source
                                 if close_source == "SportyBet close"
                                 else None),
        },
        "signature": {"alg": "HMAC-SHA256", "value": ""},
    }
    consumer = _load_consumer()
    consumer_bundle["signature"] = consumer.sign(consumer_bundle, key)
    # Prove the consumer shape accepts what was signed, shape only:
    # freshness and synthetic gates stay with the homepage caller.
    try:
        consumer._validate_shape(consumer_bundle)
    except consumer.Refused as exc:
        raise AdapterRefusal(
            "adapted bundle refused by consumer shape: %s" % exc)
    return consumer_bundle


def main(argv=None):
    """Command line: adapt one producer bundle file, or refuse."""
    parser = argparse.ArgumentParser(
        description="Adapt a producer scored bundle to the homepage "
                    "consumer shape. Refuses by name, writes nothing "
                    "on refusal.")
    parser.add_argument("--producer-bundle", required=True)
    parser.add_argument("--tracker", required=True)
    parser.add_argument("--runs-dir", required=True)
    parser.add_argument("--key-env", required=True,
                        help="name of the environment variable holding "
                             "the signing key")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    try:
        with open(args.producer_bundle, "rb") as fh:
            producer_bundle = json.loads(fh.read().decode("utf-8"))
        bundle = adapt_bundle(
            producer_bundle, tracker_path=args.tracker,
            runs_dir=args.runs_dir,
            key=os.environ.get(args.key_env, "").encode("utf-8"))
    except (OSError, ValueError, AdapterRefusal) as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return 2
    # Unique temp name in the destination folder: a fixed
    # suffix would collide between concurrent writers and is
    # refused by the fixed temp census ratchet.
    out_dir = os.path.dirname(os.path.abspath(args.out))
    fd, tmp = tempfile.mkstemp(
        dir=out_dir, prefix=".scored-bundle-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as fh:
            json.dump(bundle, fh, indent=2)
            fh.write("\n")
        os.replace(tmp, args.out)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    print("consumer bundle written: latest %s, scored_days %d, "
          "wins %d, losses %d, pushes %d"
          % (bundle["latest_scored_date"], bundle["scored_days"],
             bundle["wins"], bundle["losses"], bundle["pushes"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
