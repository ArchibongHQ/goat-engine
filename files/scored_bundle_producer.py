#!/usr/bin/env python3
"""Produce a validator-shaped scored bundle from real records only.

The historical scoring guard (files/historical_scoring_guard.py)
refuses a late scoring run unless a scored bundle in the
files/scored_record.py shape validates, names the historical date
as latest_scored_date, and carries scored_days equal to the tracker
count after one insertion. Until this module, only a synthetic test
fixture could build that shape, and a synthetic bundle must never
stand in for a real run.

Inputs are real records only: the calibration tracker, and one
scores.json or scores.json.gz per tracker day plus the edition day
under the runs directory. Any missing scores file refuses by name.
Synthetic markers refuse. Edition and calibration counts are
recomputed from headline pick rows and reconciled against each
day's summary.overall; a mismatch refuses instead of printing a
number no source row proves.

Decisive picks are headline wins and losses only. Pushes and half
grades stay out of the decisive, claimed-confidence and hit-rate
denominators, matching the validator denominator exclusions. The
edition summary is disjoint (win, loss, push, half sum to graded),
so a half win counts in n_half, never also in n_win.

Claims stay interim below the bars: hit rate and interval print
null until 30 scored days, 300 resolved per confidence bin and an
interval exist; mean closing-line value prints only above 80
percent coverage with a named close source. Publishable, reason
and claim come from the validator's own recompute_claims, so the
producer can never print a claim the validator would refuse.

The bundle is signed with the validator digest helpers. Signing
here is hash attestation over the exact bundle, not identity
proof; owner and evaluator are standing roles named by the
operator, never lane numbers.
"""
import argparse
import gzip
import hashlib
import json
import os
import re
import sys
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import historical_scoring_guard as _guard  # noqa: E402

TARGET_DAYS = 30
DECISIVE = ("W", "L")
SETTLED = ("W", "L", "P", "V", "U")
SYNTHETIC_MARKERS = ("synthetic", "fixture only", "test bundle")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SECRET_RE = re.compile(
    r"(secret|password|passwd|credential|cookie|api[-_]?key|"
    r"access[-_]?token|bearer\s+\S+|sk-[A-Za-z0-9]{8,}|"
    r"ghp_[A-Za-z0-9]{8,}|-----BEGIN)", re.IGNORECASE)


def _check_clean(value, what):
    """Refuse synthetic or secret-shaped operator-supplied strings."""
    text = str(value or "")
    for marker in SYNTHETIC_MARKERS:
        if marker in text.lower():
            raise ProducerRefusal(
                "%s carries synthetic marker %r; refusing" % (what, marker))
    if SECRET_RE.search(text):
        raise ProducerRefusal("%s is secret-shaped; refusing" % what)


def _check_date(value, what):
    """Validate a real YYYY-MM-DD date; traversal never reaches a path."""
    if not isinstance(value, str) or not DATE_RE.match(value):
        raise ProducerRefusal("%s %r is not a YYYY-MM-DD date" % (what, value))
    try:
        date.fromisoformat(value)
    except ValueError:
        raise ProducerRefusal("%s %r is not a real calendar date" % (what, value))
    return value

DENOMINATORS = {
    "edition_graded": (
        "Graded headline picks in the dated edition.",
        "edition.summary.n_graded", "edition.summary.n",
        ["ungraded", "pending", "cancelled", "not gradeable"]),
    "decisive_picks": (
        "Headline picks that won or lost outright.",
        "calibration.decisive_picks", "calibration.headline_picks",
        ["push", "half", "void", "pending", "not gradeable",
         "cancelled", "unbooked"]),
    "claimed_confidence": (
        "Decisive headline picks with a recorded claimed confidence.",
        "calibration.claimed_confidence_n",
        "calibration.claimed_confidence_denominator",
        ["decisive picks outside the eligible claimed population",
         "missing signed claimed value", "substitute claimed value"]),
    "hit_rate": (
        "Wins divided by decisive headline picks.",
        "calibration.wins", "calibration.decisive_picks",
        ["push", "half", "void", "pending", "not gradeable",
         "cancelled", "unbooked"]),
    "clv_coverage": (
        "Headline picks with a usable closing price.",
        "calibration.clv_n", "calibration.clv_denominator",
        ["cancelled", "unbooked", "not due", "ambiguous close",
         "missing close"]),
}


class ProducerRefusal(Exception):
    """A named refusal: no bundle is emitted, nothing is invented."""


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _headline_picks(picks):
    """Headline population as shipped, matching morning_scoring.

    On a stamped day only in_slip legs count. On a legacy unstamped
    day only unlabelled rows count.
    """
    rows = [p for p in picks or [] if isinstance(p, dict)]
    if any(p.get("in_slip") is not None for p in rows):
        return [p for p in rows if p.get("in_slip")]
    return [p for p in rows
            if not (p.get("labelled") is True
                    or p.get("slip_eligible") is False
                    or p.get("gate_labels"))]


def _outcome(pick):
    grade = pick.get("grade")
    return grade.get("outcome") if isinstance(grade, dict) else None


def _read_scores(runs_dir, date_iso):
    """Read one day's real scores record, or refuse by name.

    Accepts scores.json, else scores.json.gz. Returns
    (document, raw_bytes) where raw_bytes are the decompressed
    record bytes, so the source hash names the record itself.
    """
    _check_date(date_iso, "scores date")
    runs_root = os.path.realpath(runs_dir)
    folder = os.path.realpath(os.path.join(runs_root, date_iso))
    if os.path.commonpath([runs_root, folder]) != runs_root:
        raise ProducerRefusal(
            "scores folder for %s resolves outside the runs directory"
            % date_iso)
    plain = os.path.join(folder, "scores.json")
    packed = plain + ".gz"
    # Confine the resolved files too: a symlink inside the dated
    # folder must not read a record outside the runs directory.
    for candidate in (plain, packed):
        resolved = os.path.realpath(candidate)
        if os.path.commonpath([runs_root, resolved]) != runs_root:
            raise ProducerRefusal(
                "scores file for %s resolves outside the runs "
                "directory" % date_iso)
    plain_raw = packed_raw = None
    if os.path.isfile(plain):
        with open(plain, "rb") as fh:
            plain_raw = fh.read()
    if os.path.isfile(packed):
        with gzip.open(packed, "rb") as fh:
            packed_raw = fh.read()
    if plain_raw is not None and packed_raw is not None \
            and plain_raw != packed_raw:
        raise ProducerRefusal(
            "scores.json and scores.json.gz for %s disagree; "
            "refusing both records" % date_iso)
    raw = plain_raw if plain_raw is not None else packed_raw
    if raw is None:
        raise ProducerRefusal(
            "missing real scores record for %s: neither %s nor %s "
            "exists; the bundle producer refuses instead of "
            "inventing a scored day" % (date_iso, plain, packed))
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ProducerRefusal(
            "scores record for %s does not parse: %s" % (date_iso, exc))
    if not isinstance(doc, dict) or doc.get("date") != date_iso:
        raise ProducerRefusal(
            "scores record in %s names date %r, not %s; refusing a "
            "misfiled record" % (folder, (doc or {}).get("date"),
                                 date_iso))
    text = raw.decode("utf-8", "ignore").lower()
    for marker in SYNTHETIC_MARKERS:
        if marker in text:
            raise ProducerRefusal(
                "scores record for %s carries synthetic marker %r; "
                "a synthetic record never proves a real scored day"
                % (date_iso, marker))
    if not isinstance(doc.get("picks"), list) or not doc["picks"]:
        raise ProducerRefusal(
            "scores record for %s carries no pick rows; summary-only "
            "days cannot prove a bundle" % date_iso)
    return doc, raw


def _day_counts(date_iso, doc):
    """Recompute one day from headline rows, reconciled to summary.

    Returns disjoint counts plus claimed-confidence and closing-line
    aggregates. Raises ProducerRefusal when the summary disagrees
    with the rows, because then neither number is proven.
    """
    head = _headline_picks(doc["picks"])
    counts = {
        "n": len(head),
        "n_win": sum(1 for p in head if _outcome(p) == "W"),
        "n_loss": sum(1 for p in head if _outcome(p) == "L"),
        "n_push": sum(1 for p in head if _outcome(p) == "P"),
        "n_half": sum(1 for p in head if _outcome(p) in ("V", "U")),
    }
    counts["n_graded"] = (counts["n_win"] + counts["n_loss"]
                          + counts["n_push"] + counts["n_half"])
    overall = ((doc.get("summary") or {}).get("overall") or {})
    expected = {
        "n": counts["n"], "n_graded": counts["n_graded"],
        # Summary wins and losses include half grades; the bundle
        # edition summary is disjoint, so reconcile through halves.
        "n_win": counts["n_win"] + sum(
            1 for p in head if _outcome(p) == "V"),
        "n_loss": counts["n_loss"] + sum(
            1 for p in head if _outcome(p) == "U"),
        "n_push": counts["n_push"], "n_half": counts["n_half"],
    }
    for key, value in expected.items():
        if overall.get(key) != value:
            raise ProducerRefusal(
                "scores summary for %s disagrees with headline rows "
                "on %s: summary %r, rows %d; refusing both numbers"
                % (date_iso, key, overall.get(key), value))
    conf = [float(p["confidence"]) for p in head
            if _outcome(p) in DECISIVE and _is_number(p.get("confidence"))
            and 0 <= p["confidence"] <= 100]
    # Headline closing-line value is the SportyBet tier only, mean
    # recomputed from clv_log; sharp and soft closes never pool
    # into it and never earn the SportyBet close source name.
    clv_rows = [p["clv"] for p in head
                if isinstance(p.get("clv"), dict)
                and p["clv"].get("clv") == "available"
                and p["clv"].get("usable") is True
                and p["clv"].get("closing_source_tier") == "sportybet"
                and _is_number(p["clv"].get("clv_log"))]
    # Per-bin resolved counts decisive rows only, in the same
    # 10-point confidence bands the scorecard prints. Recomputed
    # from rows because by_confidence_band win and loss counts
    # include half grades, which the decisive denominator excludes.
    # All ten confidence bands start at zero so an empty band
    # reports a per-bin minimum of zero, never the smallest
    # populated band. Missing confidence is not a confidence bin.
    bands = {"%d-%d%%" % (lo, lo + 10): 0 for lo in range(0, 100, 10)}
    for pick in head:
        if _outcome(pick) not in DECISIVE:
            continue
        conf_value = pick.get("confidence")
        if _is_number(conf_value) and 0 <= conf_value <= 100:
            lo = min(int(conf_value // 10) * 10, 90)
            bands["%d-%d%%" % (lo, lo + 10)] += 1
    return {
        "counts": counts, "head": head,
        "conf_sum": sum(conf), "conf_n": len(conf),
        "clv_n": len(clv_rows),
        "clv_pct_sum": sum(float(r["clv_log"]) * 100 for r in clv_rows),
        "bands": bands,
    }


def _decimal_pct(numerator, denominator):
    """Percent as a six-place decimal string, validator shape."""
    value = (Decimal(str(numerator)) * 100
             / Decimal(str(denominator))).quantize(
                 Decimal("0.000001"), rounding=ROUND_HALF_UP)
    return str(value)


def build_bundle(tracker_path, runs_dir, edition_date, generation_ids,
                 generated_at_wat, signed_at_wat, scoring_owner_role,
                 evaluator_role):
    """Build the signed bundle dict from real tracker and scores.

    Scored days are the tracker days plus the edition day when it is
    not yet in the tracker, which is exactly the count the guard
    checks after one historical insertion. Raises ProducerRefusal
    by name on any missing, synthetic or inconsistent record.
    """
    if not os.path.isfile(tracker_path):
        raise ProducerRefusal(
            "missing calibration tracker at %s" % tracker_path)
    with open(tracker_path, "rb") as fh:
        tracker_raw = fh.read()
    try:
        tracker = json.loads(tracker_raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ProducerRefusal("tracker does not parse: %s" % exc)
    _check_clean(tracker_raw.decode("utf-8", "ignore"), "tracker record")
    entries = tracker.get("days")
    if not isinstance(entries, list) or not entries:
        raise ProducerRefusal("tracker carries no dated scored days")
    dates = []
    for entry in entries:
        if not isinstance(entry, dict) or not entry.get("date"):
            raise ProducerRefusal(
                "tracker carries a malformed day entry %r; refusing "
                "to undercount scored days" % (entry,))
        dates.append(_check_date(entry["date"], "tracker date"))
    _check_date(edition_date, "edition date")
    for generation_id in generation_ids or []:
        _check_clean(generation_id, "generation identifier")
    _check_clean(scoring_owner_role, "scoring owner role")
    _check_clean(evaluator_role, "evaluator role")
    if len(set(dates)) != len(dates):
        raise ProducerRefusal(
            "tracker carries a duplicate scored date; refusing to "
            "count one day twice")
    scored_dates = sorted(set(dates) | {edition_date})
    if scored_dates[-1] != edition_date:
        raise ProducerRefusal(
            "tracker already holds scored day %s after edition %s; "
            "a bundle naming %s as latest would misstate the "
            "record and its scored_days could not reconcile to "
            "the tracker after one insertion"
            % (scored_dates[-1], edition_date, edition_date))

    days = {}
    scores_hash = hashlib.sha256()
    for date_iso in scored_dates:
        doc, raw = _read_scores(runs_dir, date_iso)
        days[date_iso] = _day_counts(date_iso, doc)
        scores_hash.update(date_iso.encode())
        scores_hash.update(b"\0")
        scores_hash.update(raw)
        scores_hash.update(b"\0")

    wins = sum(d["counts"]["n_win"] for d in days.values())
    losses = sum(d["counts"]["n_loss"] for d in days.values())
    decisive = wins + losses
    headline = sum(d["counts"]["n"] for d in days.values())
    conf_n = sum(d["conf_n"] for d in days.values())
    conf_sum = sum(d["conf_sum"] for d in days.values())
    clv_n = sum(d["clv_n"] for d in days.values())
    clv_pct_sum = sum(d["clv_pct_sum"] for d in days.values())
    bands = {}
    for day in days.values():
        for band, resolved in day["bands"].items():
            bands[band] = bands.get(band, 0) + resolved
    per_bin_min = min(bands.values()) if bands else 0

    edition = days[edition_date]
    hits = []
    for pick in edition["head"]:
        if _outcome(pick) != "W":
            continue
        odds = pick.get("odds")
        if not _is_number(odds) or odds <= 1:
            raise ProducerRefusal(
                "edition win for %s carries no usable odds above 1; "
                "refusing to print a hit row without its price"
                % edition_date)
        home, away = pick.get("home"), pick.get("away")
        if not home or not away or not pick.get("market") \
                or not pick.get("outcome"):
            raise ProducerRefusal(
                "edition win for %s lacks fixture, market or outcome; "
                "refusing an unnamed hit row" % edition_date)
        for value in (home, away, pick.get("league"),
                       pick["market"], pick["outcome"]):
            _check_clean(value, "edition hit row")
        hits.append({
            "fixture": "%s v %s" % (home, away),
            "league": pick.get("league") or None,
            "market": pick["market"], "outcome": pick["outcome"],
            "odds_decimal": str(Decimal(str(odds)).quantize(
                Decimal("0.000001"), rounding=ROUND_HALF_UP)),
            "result": "win",
        })

    coverage_above = headline > 0 and clv_n * 100 > 80 * headline
    bundle = {
        "schema_version": 1,
        "generated_at_wat": generated_at_wat,
        "timezone": "Africa/Lagos",
        "latest_scored_date": edition_date,
        "edition": {"date": edition_date,
                    "summary": edition["counts"], "hits": hits},
        "calibration": {
            "scored_days": len(scored_dates), "target_days": TARGET_DAYS,
            "decisive_picks": decisive, "wins": wins, "losses": losses,
            "headline_picks": headline,
            "claimed_confidence_n": conf_n,
            "claimed_confidence_denominator": conf_n,
            "claimed_confidence_pct": (
                _decimal_pct(conf_sum, conf_n * 100) if conf_n else None),
            # Hit rate prints only when every bar can pass; below
            # 30 days or 300 per bin the validator refuses a rate.
            "hit_rate_pct": None, "hit_rate_ci": None,
            "per_bin_min_resolved": per_bin_min,
            "clv_n": clv_n, "clv_denominator": headline,
            "mean_clv_pct": (
                str((Decimal(str(clv_pct_sum)) / Decimal(clv_n)).quantize(
                    Decimal("0.000001"), rounding=ROUND_HALF_UP))
                if coverage_above and clv_n else None),
            "claim": "",
        },
        "denominators": {
            key: {"plain_definition": definition,
                  "numerator_field": numerator,
                  "denominator_field": denominator,
                  "excludes": list(excludes)}
            for key, (definition, numerator, denominator, excludes)
            in DENOMINATORS.items()},
        "claims_policy": {
            "hit_rate_bar": {"scored_days_min": 30,
                             "resolved_per_bin_min": 300,
                             "confidence_interval_required": True},
            "clv_bar": {"coverage_min_pct": "80.000000",
                        "close_source_required": True},
            "publishable": False, "reason": "",
            "close_source": ("SportyBet close" if coverage_above
                             and clv_n else None),
        },
        "source": {
            "tracker_sha256": hashlib.sha256(tracker_raw).hexdigest(),
            "scores_sha256": scores_hash.hexdigest(),
            "generation_ids": sorted(set(generation_ids or [])),
            "scoring_owner_role": scoring_owner_role,
            "evaluator_role": evaluator_role,
            "producer_command": (
                "scored_bundle_producer.py --tracker TRACKER "
                "--runs-dir RUNS --edition-date %s" % edition_date),
            "signing": {"owner_role": scoring_owner_role,
                        "evaluator_role": evaluator_role,
                        "signed_at_wat": signed_at_wat,
                        "attestation_sha256": "0" * 64},
        },
        "bundle_sha256": "0" * 64,
    }
    if not bundle["source"]["generation_ids"]:
        raise ProducerRefusal(
            "no generation identifier named; the bundle source must "
            "name the board generation it was scored from")

    # Claims wording comes from the validator recompute, never from
    # producer prose, so producer and validator cannot disagree.
    sr = _guard.load_scored_record()
    publishable, first_unmet, _reason_id, claim_id = \
        sr.recompute_claims(bundle)
    bundle["claims_policy"]["publishable"] = publishable
    bundle["claims_policy"]["reason"] = sr.REASON_TEMPLATES[first_unmet]
    bundle["calibration"]["claim"] = sr.CLAIM_TEMPLATES[claim_id]
    bundle["source"]["signing"]["attestation_sha256"] = \
        sr.attestation_digest(bundle)
    bundle["bundle_sha256"] = sr.bundle_digest(bundle)

    result = sr.validate_bundle(json.dumps(bundle).encode())
    if result.get("exit") != 0:
        codes = [r.get("code") for r in result.get("refusals") or []]
        raise ProducerRefusal(
            "produced bundle refused by validator: %s"
            % (", ".join(c for c in codes if c) or "unknown refusal"))
    return bundle


def main(argv=None):
    """Command line: write the bundle only when every record proves."""
    parser = argparse.ArgumentParser(
        description="Build a scored bundle from real tracker and "
                    "scores records. Refuses by name, writes nothing "
                    "on refusal.")
    parser.add_argument("--tracker", required=True)
    parser.add_argument("--runs-dir", required=True)
    parser.add_argument("--edition-date", required=True)
    parser.add_argument("--generation-id", action="append", required=True)
    parser.add_argument("--generated-at-wat", required=True)
    parser.add_argument("--signed-at-wat", required=True)
    parser.add_argument("--scoring-owner-role", required=True)
    parser.add_argument("--evaluator-role", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    try:
        bundle = build_bundle(
            tracker_path=args.tracker, runs_dir=args.runs_dir,
            edition_date=args.edition_date,
            generation_ids=args.generation_id,
            generated_at_wat=args.generated_at_wat,
            signed_at_wat=args.signed_at_wat,
            scoring_owner_role=args.scoring_owner_role,
            evaluator_role=args.evaluator_role)
    except ProducerRefusal as exc:
        print("REFUSED: %s" % exc, file=sys.stderr)
        return 2
    tmp = args.out + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(bundle, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, args.out)
    print("scored bundle written: latest %s, scored_days %d, "
          "decisive %d" % (bundle["latest_scored_date"],
                           bundle["calibration"]["scored_days"],
                           bundle["calibration"]["decisive_picks"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
