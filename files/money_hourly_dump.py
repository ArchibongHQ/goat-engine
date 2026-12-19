"""Hourly money dump producer and manifest validator (Q40 shape).

One dump per hour of the three money tables, encrypted before it
leaves the box, with a manifest entry that proves what shipped and
how old the newest dump is. This module connects to nothing: the
caller supplies records and an encryptor, and owns the database
read, the key route and the upload. The encryptor is the
AES-256-GCM encryptor from the backup encryption work, injected as
encryptor(plaintext, object_key) -> (ciphertext, encryption_block)
so key material never enters this module, a plan or a manifest.

Every refusal is loud: DumpRefused names each problem and no
partial dump or manifest entry is produced.
"""
import base64
import hashlib
import json
from datetime import datetime, timedelta, timezone

MONEY_TABLES = ("subscriptions", "quota_ledger", "billing_audit")
DESTINATION_PREFIX = "goat-backup/money/"
CADENCE_MINUTES = 60
STALE_AFTER_HOURS = 2.0
KEY_MATERIAL_FIELDS = {"key", "secret", "passphrase", "password",
                       "key_material", "private_key"}


class DumpRefused(ValueError):
    """A dump or plan was refused; str() names every problem."""


def encryption_problems(enc):
    if not isinstance(enc, dict) or not enc:
        return ["encryption: missing, dump would ship unencrypted"]
    problems = []
    if enc.get("algorithm") != "aes-256-gcm":
        problems.append("encryption: algorithm must be aes-256-gcm")
    if enc.get("key_source") != "secure-vault":
        problems.append("encryption: key_source must be secure-vault, "
                        "the only approved key route")
    if not str(enc.get("key_id") or "").strip():
        problems.append("encryption: key_id missing")
    leaked = sorted(KEY_MATERIAL_FIELDS & set(enc))
    if leaked:
        problems.append(f"encryption: key material fields present "
                        f"{leaked}, keys never sit in plans or manifests")
    return problems


def plan_problems(plan):
    """Validate an hourly money dump plan dict. Empty list is good."""
    if not isinstance(plan, dict):
        return ["plan: not an object"]
    problems = []
    if plan.get("cadence_minutes") != CADENCE_MINUTES:
        problems.append("cadence must be hourly, 60 minutes")
    tables = tuple(plan.get("tables") or ())
    for table in MONEY_TABLES:
        if table not in tables:
            problems.append(f"money table missing: {table}")
    extra = sorted(set(tables) - set(MONEY_TABLES))
    if extra:
        problems.append(f"tables outside the money set: {extra}")
    problems += encryption_problems(plan.get("encryption"))
    if plan.get("destination_prefix") != DESTINATION_PREFIX:
        problems.append(f"destination must be {DESTINATION_PREFIX}")
    if not plan.get("daily_full"):
        problems.append("daily full database backup not in plan")
    retention = plan.get("retention_hours")
    if not isinstance(retention, (int, float)) or retention <= 0:
        problems.append("retention_hours must be a positive number")
    return problems


def _record_problems(records):
    if not isinstance(records, dict):
        return ["records: not an object keyed by table"]
    problems = []
    for table in MONEY_TABLES:
        if table not in records:
            problems.append(f"money table missing: {table}")
    extra = sorted(set(records) - set(MONEY_TABLES))
    if extra:
        problems.append(f"tables outside the money set: {extra}")
    for table in MONEY_TABLES:
        rows = records.get(table)
        if rows is None:
            continue
        if not isinstance(rows, list):
            problems.append(f"{table}: rows must be a list")
        elif any(not isinstance(row, dict) for row in rows):
            problems.append(f"{table}: every record must be an object")
    return problems


def object_key_for(taken_at):
    taken = taken_at.astimezone(timezone.utc)
    return (DESTINATION_PREFIX
            + taken.strftime("%Y/%m/%d/%H00Z.json.enc"))


def produce_hourly_dump(records, *, taken_at, plan, encryptor):
    """Build one hourly dump. Returns (object_key, ciphertext, entry).

    Raises DumpRefused, producing nothing, on any problem: bad plan,
    missing or extra table, off-hour or timezone-naive slot, missing
    encryptor, or an encryption block that fails validation.
    """
    problems = plan_problems(plan) + _record_problems(records)
    if not isinstance(taken_at, datetime) or taken_at.tzinfo is None:
        problems.append("taken_at must be a timezone-aware datetime")
    elif taken_at.minute or taken_at.second or taken_at.microsecond:
        problems.append("taken_at must sit on the hour, one dump "
                        "per hourly slot")
    if encryptor is None:
        problems.append("encryptor missing, plaintext dump refused")
    if problems:
        raise DumpRefused("; ".join(problems))

    taken = taken_at.astimezone(timezone.utc)
    key = object_key_for(taken)
    payload = {
        "kind": "hourly-money-dump",
        "taken_at": taken.isoformat().replace("+00:00", "Z"),
        "tables": {table: records[table] for table in MONEY_TABLES},
    }
    plaintext = json.dumps(payload, sort_keys=True,
                           separators=(",", ":")).encode()
    plaintext_sha256 = hashlib.sha256(plaintext).hexdigest()
    ciphertext, block = encryptor(plaintext, key)

    problems = encryption_problems(block)
    if isinstance(block, dict):
        if block.get("key_id") != plan["encryption"].get("key_id"):
            problems.append("encryption: key_id does not match the plan")
        if block.get("plaintext_sha256") != plaintext_sha256:
            problems.append("encryption: plaintext_sha256 does not "
                            "match the dump bytes")
        try:
            nonce = base64.b64decode(str(block.get("nonce") or ""),
                                     validate=True)
        except Exception:
            nonce = b""
        if len(nonce) != 12:
            problems.append("encryption: nonce must decode to 12 bytes")
    if not isinstance(ciphertext, (bytes, bytearray)) or not ciphertext:
        problems.append("ciphertext: empty or not bytes")
    elif plaintext in bytes(ciphertext):
        problems.append("ciphertext: contains the plaintext, "
                        "encryption did not happen")
    if problems:
        raise DumpRefused("; ".join(problems))

    row_counts = {table: len(records[table]) for table in MONEY_TABLES}
    entry = {
        "kind": "hourly-money-dump",
        "key": key,
        "taken_at": payload["taken_at"],
        "cadence_minutes": CADENCE_MINUTES,
        "row_counts": row_counts,
        "total_rows": sum(row_counts.values()),
        "plaintext_sha256": plaintext_sha256,
        "ciphertext_sha256": hashlib.sha256(
            bytes(ciphertext)).hexdigest(),
        "ciphertext_size": len(ciphertext),
        "encryption": dict(block),
    }
    problems = manifest_problems(entry, bytes(ciphertext))
    if problems:
        raise DumpRefused("; ".join(problems))
    return key, bytes(ciphertext), entry


def _parse_taken(entry):
    raw = str(entry.get("taken_at") or "")
    try:
        taken = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return taken if taken.tzinfo is not None else None


def manifest_problems(entry, ciphertext=None):
    """Validate one manifest entry, and its ciphertext when given."""
    if not isinstance(entry, dict):
        return ["manifest: not an object"]
    problems = []
    if entry.get("kind") != "hourly-money-dump":
        problems.append("manifest: kind must be hourly-money-dump")
    taken = _parse_taken(entry)
    if taken is None:
        problems.append("manifest: taken_at missing or not "
                        "timezone-aware")
    elif entry.get("key") != object_key_for(taken):
        problems.append("manifest: key does not match the hourly slot")
    if entry.get("cadence_minutes") != CADENCE_MINUTES:
        problems.append("manifest: cadence must be hourly, 60 minutes")
    counts = entry.get("row_counts")
    if not isinstance(counts, dict) or set(counts) != set(MONEY_TABLES):
        problems.append("manifest: row_counts must cover exactly the "
                        "three money tables")
    elif any(not isinstance(n, int) or n < 0 for n in counts.values()):
        problems.append("manifest: row counts must be non-negative "
                        "integers")
    elif entry.get("total_rows") != sum(counts.values()):
        problems.append("manifest: total_rows does not match row_counts")
    problems += encryption_problems(entry.get("encryption"))
    enc = entry.get("encryption") or {}
    if enc.get("plaintext_sha256") != entry.get("plaintext_sha256"):
        problems.append("manifest: encryption plaintext_sha256 does "
                        "not match the entry")
    if ciphertext is not None:
        if entry.get("ciphertext_size") != len(ciphertext):
            problems.append("manifest: ciphertext_size mismatch")
        if entry.get("ciphertext_sha256") != hashlib.sha256(
                ciphertext).hexdigest():
            problems.append("manifest: ciphertext_sha256 mismatch, "
                            "bytes were swapped or tampered with")
    return problems


def _sorted_valid(entries):
    valid, problems = [], []
    for entry in entries:
        found = manifest_problems(entry)
        if found:
            problems.append(
                f"{entry.get('key') if isinstance(entry, dict) else entry}"
                f": {'; '.join(found)}")
        else:
            valid.append(entry)
    valid.sort(key=lambda e: _parse_taken(e))
    return valid, problems


def sequence_problems(entries):
    """Gaps or duplicate hourly slots across manifest entries."""
    valid, problems = _sorted_valid(entries)
    for prev, cur in zip(valid, valid[1:]):
        delta = _parse_taken(cur) - _parse_taken(prev)
        if delta == timedelta(0):
            problems.append(f"duplicate hourly slot: {cur['key']}")
        elif delta != timedelta(hours=1):
            problems.append(
                f"gap: {prev['key']} to {cur['key']} is "
                f"{delta.total_seconds() / 3600:.2f} hours, not 1")
    return problems


def newest_age_hours(entries, now):
    """Age of the newest valid dump in hours, or None if none valid."""
    valid, _ = _sorted_valid(entries)
    if not valid:
        return None
    return (now - _parse_taken(valid[-1])).total_seconds() / 3600


def is_stale(entries, now, stale_after_hours=STALE_AFTER_HOURS):
    age = newest_age_hours(entries, now)
    return age is None or age > stale_after_hours


def retention_plan(entries, *, now, retention_hours):
    """Which dumps retention may delete. The newest valid dump is
    always kept, and an invalid entry is never auto-deleted: it is
    named in problems for a human instead."""
    if not isinstance(retention_hours, (int, float)) \
            or retention_hours <= 0:
        raise DumpRefused("retention_hours must be a positive number")
    valid, problems = _sorted_valid(entries)
    cutoff = now - timedelta(hours=retention_hours)
    keep, delete = [], []
    for index, entry in enumerate(valid):
        newest = index == len(valid) - 1
        if newest or _parse_taken(entry) >= cutoff:
            keep.append(entry["key"])
        else:
            delete.append(entry["key"])
    return {"keep": keep, "delete": delete, "problems": problems}
