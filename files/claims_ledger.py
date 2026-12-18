"""Claims ledger check against the public record and feed (B55, Q09).

B48 builds the daily public record artifact and its publishable gate.
This module is the check a human publish step records against the
exact copy before anything goes public. It never publishes: there is
no publish path, the CLI refuses a publish flag, the ledger refuses
the public site folders, and every verdict carries published false.

A copy is allowed only when all of these hold:

- The artifact is the B48 daily public record, unpublished, with its
  gate passing and its fingerprint recomputing from its contents.
- The website feed agrees with the artifact on every headline field,
  so copy cannot quote one surface against the other. The feed keeps
  its own publishable flag false by design; the artifact gate is the
  authority and the feed is checked for agreement, not for that flag.
- No banned claim word appears, profit language included.
- Every number in the copy, digits or spelled out, traces to a number
  in the artifact or the feed. Hashes and timestamps are excluded
  from the traceable set, so a digit inside a fingerprint cannot
  license a figure. Percent fields also trace as fractions.
- A performance figure carries its context: a hit rate needs the
  sample, the interval and the as-of date in the same copy, closing
  line value needs its coverage, and a flat stake result needs the
  units. A cherry-picked number on its own refuses.

Each check, allowed or refused, can be recorded on an append-only
hash-chained ledger binding the exact copy hash, the artifact
fingerprint and the feed hash. Edit the copy, the record or the feed
and the recorded verdict no longer binds.
"""
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from public_record_artifact import BANNED_CLAIM_WORDS, PUBLISH_SURFACES

_NUMBER = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?%?|(?<![\w.])\.\d+%?")
_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_HEX64 = re.compile(r"\b[0-9a-f]{64}\b")
_PROFIT = re.compile(r"\bprofit(s|able|ability)?\b", re.IGNORECASE)
_SKIP_KEYS = {"fingerprint", "sha256", "generated_at", "updated_at"}
_WORD_NUMBERS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
    "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
    "ninety": 90, "hundred": 100, "thousand": 1000, "million": 1000000,
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5,
    "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10,
}


def _sha256_text(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _stable_hash(value, drop=()):
    stable = {k: v for k, v in value.items() if k not in drop} \
        if isinstance(value, dict) else value
    return _sha256_text(json.dumps(stable, sort_keys=True))


def feed_hash(feed):
    return _stable_hash(feed, drop=("updated_at",))


def _tokens(text):
    """(value, decimals, raw) for every number token in text."""
    cleaned = _HEX64.sub(" ", _DATE.sub(" ", text))
    found = []
    for match in _NUMBER.finditer(cleaned):
        raw = match.group(0)
        digits = raw.rstrip("%").replace(",", "")
        decimals = len(digits.split(".")[1]) if "." in digits else 0
        found.append((float(digits), decimals, raw))
    words = re.findall(r"[a-z]+", cleaned.lower())
    run = []
    for word in words + [""]:
        if word in _WORD_NUMBERS:
            run.append(word)
            continue
        if run:
            found.append((_word_value(run), 0, " ".join(run)))
            run = []
    return found


def _word_value(run):
    total, current = 0, 0
    for word in run:
        value = _WORD_NUMBERS[word]
        if value == 100:
            current = max(current, 1) * 100
        elif value >= 1000:
            total += max(current, 1) * value
            current = 0
        else:
            current += value
    return float(total + current)


def _allowed_numbers(value, key=""):
    allowed = set()
    if isinstance(value, dict):
        for name, item in value.items():
            if name not in _SKIP_KEYS:
                allowed |= _allowed_numbers(item, name)
    elif isinstance(value, (list, tuple)):
        for item in value:
            allowed |= _allowed_numbers(item, key)
    elif isinstance(value, bool):
        pass
    elif isinstance(value, (int, float)):
        allowed.add(float(value))
        if key.endswith("_pct"):
            allowed.add(round(float(value) / 100, 6))
    elif isinstance(value, str):
        for number, _decimals, _raw in _tokens(value):
            allowed.add(number)
            allowed.add(round(number / 100, 6))
    return allowed


def _traceable(value, decimals, allowed):
    return any(round(candidate, decimals) == round(value, decimals)
               for candidate in allowed)


def _feed_reasons(artifact, feed):
    if not isinstance(feed, dict):
        return ["feed is not a record"]
    head = artifact.get("headline") or {}
    pairs = [
        ("scored_days", artifact.get("scored_days"), feed.get("scored_days")),
        ("decisive picks", head.get("sample_size"),
         feed.get("decisive_picks")),
        ("hit_rate_pct", head.get("hit_rate_pct"), feed.get("hit_rate_pct")),
        ("stated confidence", head.get("stated_confidence_pct"),
         feed.get("claimed_confidence_pct")),
        ("mean_clv_pct", head.get("mean_clv_pct"), feed.get("mean_clv_pct")),
        ("clv_coverage_pct", head.get("clv_coverage_pct"),
         feed.get("clv_coverage_pct")),
        ("as_of_date", head.get("as_of_date"),
         feed.get("latest_scored_date")),
        ("claim", artifact.get("claim"), feed.get("claim")),
        ("status", artifact.get("status"), feed.get("status")),
        ("target_days", artifact.get("target_days"),
         feed.get("target_days")),
    ]
    return ["feed disagrees with public record on %s" % name
            for name, record_value, feed_value in pairs
            if record_value != feed_value]


def _context_reasons(copy, values, artifact):
    head = artifact.get("headline") or {}
    ci = head.get("hit_rate_ci") or {}
    lowered = copy.lower()
    reasons = []

    def present(number):
        return number is not None and any(
            round(value, 4) == round(float(number), 4) for value in values)

    def require(label, needed):
        missing = [name for name, number in needed if not present(number)]
        if head.get("as_of_date") not in copy:
            missing.append("as-of date")
        if missing:
            reasons.append("%s without %s in the same copy"
                           % (label, ", ".join(missing)))

    if "hit rate" in lowered:
        require("hit rate", [("sample size", head.get("sample_size")),
                             ("hit rate", head.get("hit_rate_pct")),
                             ("interval low", ci.get("low_pct")),
                             ("interval high", ci.get("high_pct"))])
    if "closing-line value" in lowered or re.search(r"\bclv\b", lowered):
        require("closing-line value",
                [("mean closing-line value", head.get("mean_clv_pct")),
                 ("coverage", head.get("clv_coverage_pct")),
                 ("sample size", head.get("sample_size"))])
    if "return on stake" in lowered or re.search(r"\broi\b", lowered):
        require("return on stake",
                [("flat stake units", head.get("flat_stake_units")),
                 ("return on stake", head.get("flat_stake_roi_pct")),
                 ("sample size", head.get("sample_size"))])
    return reasons


def check_copy(copy, artifact, feed):
    """Verdict for exact copy against record and feed. Never publishes."""
    reasons = []
    if not isinstance(copy, str) or not copy.strip():
        reasons.append("copy is empty")
        copy = copy if isinstance(copy, str) else ""
    if not isinstance(artifact, dict) \
            or artifact.get("kind") != "daily_public_record":
        reasons.append("public record artifact is missing or wrong kind")
        artifact = artifact if isinstance(artifact, dict) else {}
    if artifact.get("published") is not False:
        reasons.append("public record artifact is not marked unpublished")
    gate = artifact.get("gate") or {}
    if artifact.get("publishable") is not True or gate.get("reasons"):
        reasons.append("public record is not publishable: %s"
                       % "; ".join(gate.get("reasons") or ["gate not passed"]))
    fingerprint = _stable_hash(artifact, drop=("generated_at", "fingerprint"))
    if artifact.get("fingerprint") != fingerprint:
        reasons.append("public record fingerprint does not recompute")
    reasons += _feed_reasons(artifact, feed)
    lowered = copy.lower()
    for word in BANNED_CLAIM_WORDS:
        pattern = re.escape(word) if word == "100%" \
            else r"\b" + re.escape(word) + r"\b"
        if re.search(pattern, lowered):
            reasons.append("banned word in copy: %s" % word)
    if _PROFIT.search(copy) and "banned word in copy: profit" not in reasons:
        reasons.append("banned word in copy: profit")
    known_dates = set(_DATE.findall(json.dumps(
        {k: v for k, v in artifact.items() if k not in _SKIP_KEYS})))
    for date in _DATE.findall(copy):
        if date not in known_dates:
            reasons.append("date not in public record: %s" % date)
    allowed = _allowed_numbers(artifact) | _allowed_numbers(feed)
    tokens = _tokens(copy)
    for value, decimals, raw in tokens:
        if not _traceable(value, decimals, allowed):
            reasons.append("untraceable number in copy: %s" % raw)
    reasons += _context_reasons(copy, [v for v, _d, _r in tokens], artifact)
    return {
        "allowed": not reasons,
        "reasons": reasons,
        "published": False,
        "copy_sha256": _sha256_text(copy),
        "artifact_fingerprint": artifact.get("fingerprint"),
        "feed_sha256": feed_hash(feed) if isinstance(feed, dict) else None,
        "numbers_checked": len(tokens),
    }


def _read_ledger(path):
    if not os.path.exists(path):
        return []
    with open(path) as fh:
        return [json.loads(line) for line in fh if line.strip()]


def verify_ledger(path):
    """Recompute the hash chain. A tampered or reordered row fails."""
    try:
        rows = _read_ledger(path)
    except Exception as exc:
        return {"ok": False, "entries": 0, "reason": "unreadable: %s" % exc}
    prev = None
    for index, row in enumerate(rows, start=1):
        body = {k: v for k, v in row.items() if k != "hash"}
        if row.get("seq") != index or row.get("prev_hash") != prev \
                or row.get("hash") != _stable_hash(body):
            return {"ok": False, "entries": len(rows),
                    "reason": "ledger chain broken at seq %s" % index}
        prev = row["hash"]
    return {"ok": True, "entries": len(rows), "reason": None}


def record_check(copy, artifact, feed, ledger_path, surface="unknown"):
    """Record one verdict, allowed or refused. Refuses publish surfaces
    and refuses to extend a ledger whose chain no longer verifies."""
    target = os.path.abspath(ledger_path).replace(os.sep, "/")
    for publish_surface in PUBLISH_SURFACES:
        if publish_surface in target:
            raise ValueError("refusing to write a claims ledger into "
                             "publish surface %s" % publish_surface)
    existing = verify_ledger(ledger_path)
    if not existing["ok"]:
        raise ValueError("refusing to extend a broken claims ledger: %s"
                         % existing["reason"])
    verdict = check_copy(copy, artifact, feed)
    rows = _read_ledger(ledger_path)
    entry = {
        "seq": len(rows) + 1,
        "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "surface": surface,
        "allowed": verdict["allowed"],
        "reasons": verdict["reasons"],
        "published": False,
        "copy_sha256": verdict["copy_sha256"],
        "artifact_fingerprint": verdict["artifact_fingerprint"],
        "feed_sha256": verdict["feed_sha256"],
        "numbers_checked": verdict["numbers_checked"],
        "prev_hash": rows[-1]["hash"] if rows else None,
    }
    entry["hash"] = _stable_hash(entry)
    directory = os.path.dirname(os.path.abspath(ledger_path))
    os.makedirs(directory, exist_ok=True)
    with open(ledger_path, "a") as fh:
        fh.write(json.dumps(entry, sort_keys=True) + "\n")
    return entry


def binding_ok(entry, copy, artifact, feed):
    """True only when a recorded allowed verdict still binds the exact
    copy, record and feed it was checked against. This is the gate a
    human publish step consults; it publishes nothing itself."""
    reasons = []
    if not isinstance(entry, dict) or entry.get("allowed") is not True:
        reasons.append("no allowed claims check recorded for this copy")
    verdict = check_copy(copy, artifact, feed)
    if not verdict["allowed"]:
        reasons += verdict["reasons"]
    if isinstance(entry, dict):
        if entry.get("copy_sha256") != verdict["copy_sha256"]:
            reasons.append("copy changed since the claims check, check again")
        if entry.get("artifact_fingerprint") \
                != verdict["artifact_fingerprint"]:
            reasons.append("public record changed since the claims check")
        if entry.get("feed_sha256") != verdict["feed_sha256"]:
            reasons.append("feed changed since the claims check")
    return {"ok": not reasons, "reasons": reasons, "published": False}


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if any(a.startswith("--publish") for a in sys.argv[1:]):
        print("refused: this tool checks and records only, "
              "it never publishes", file=sys.stderr)
        raise SystemExit(2)
    if len(args) != 4:
        print("usage: claims_ledger.py COPY ARTIFACT_JSON FEED_JSON "
              "LEDGER_JSONL", file=sys.stderr)
        raise SystemExit(2)
    with open(args[0]) as fh:
        copy_text = fh.read()
    with open(args[1]) as fh:
        artifact_data = json.load(fh)
    with open(args[2]) as fh:
        feed_data = json.load(fh)
    recorded = record_check(copy_text, artifact_data, feed_data, args[3])
    print(json.dumps(recorded, indent=2))
    raise SystemExit(0 if recorded["allowed"] else 1)
