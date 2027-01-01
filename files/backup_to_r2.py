#!/usr/bin/env python3
"""GOAT backup to Cloudflare R2 bucket goat-ai-bundles.

Dropbox backup stopped 15 Dec 2026 (Peter correction: R2 only, not both).
The goat-dropbox-backup job stays disabled; this script is the only
off-machine backup path. backup_to_dropbox.py is imported only for its
local helpers (compress_day, build_db_snapshot, folder_fingerprint,
sha256_file, staging paths). Nothing is uploaded to Dropbox here.

Upload route: the goat-backup-upload worker writes to R2. Short-lived
scoped tokens are minted per upload through the Cloudflare connector;
the worker secret is rotated inside the connector call and is never
stored locally, in files, or in logs. Minting rotates the secret, so
only one backup process may run at a time: the flock below enforces
that locally, and no other tool may mint while a run is active.

Layout in the bucket:
  goat-backup/runs/<YYYY-MM-DD>.tar.xz   one archive per settled run day
  goat-backup/goat_history.db.xz         latest DB snapshot, overwritten
  goat-backup/repo/<date>-<head>.tar.xz  daily git bundle plus dirty
                                         patch, untracked, live state
Files over PART bytes are split into <key>.partNNN objects plus a
<key>.manifest.json object recording whole-file and per-part size and
sha256. Restore joins the parts in order and verifies the hashes.

Verification, every upload: the worker response size must equal the
local size, then the R2 object list must show every part and the
manifest object with the same size and etag. A mismatch fails the run.
--verify-only re-checks every local manifest entry against the live
R2 list without minting or uploading anything.

Retention: nothing is pruned. When the goat-backup prefix reaches
WARN_BYTES (8 GB of the 10 GB free tier) the run logs a WARN line and
the daily job reports it; pruning is a human decision after that.

Usage:
  backup_to_r2.py [--only-days 2026-12-12,...] [--skip-db] [--force]
  backup_to_r2.py --verify-only
  backup_to_r2.py --restore-check <key> [--require-encryption]
  backup_to_r2.py --restore-download <key> --out <dir>
  backup_to_r2.py --restore-drill-local <archive.tar.xz> --out <dir>
                  [--sha256 <hex>]

Encryption scope (B32): validate_backup_config checks the bucket and
prefix split with one scoped token per bucket, and the encryption
block. The key itself only ever arrives through the secure route
(Secure Vault); config and manifests carry a key id, never key
material. With GOAT_BACKUP_REQUIRE_ENCRYPTION=1 an upload refuses to
mint a token unless valid encryption metadata is supplied for the
already encrypted file, so plaintext cannot ship by accident once
the key step is done. --restore-check judges a manifest against the
object list only and downloads nothing. --restore-download is the
real drill: it mints scoped tokens, downloads every part through
the worker GET route, joins the parts, verifies each part hash
and the whole-file hash against the manifest, then extracts a
.tar.xz archive into the named output folder only. It never
overwrites live data; the caller names a scratch folder.
--restore-drill-local drills an archive already on disk: no
credential, no mint, no object list, no manifest. It checks the
optional sha256, then extracts through the same member judge as
--restore-download into the named folder only, and never deletes
or overwrites the archive or any existing target.
  backup_to_r2.py --engine-snapshot --engine-repo <path> --engine-head <sha>

Engine snapshot is a one-off final snapshot, not part of the daily job.
Run it only after the completion bar is met: repo and live files
hash-identical, release SHA recorded, preflight passed. It refuses to
run unless the repo HEAD equals --engine-head and tracked files are
clean, and it records that exact SHA in the upload manifest.
"""
import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).parent))
import backup_to_dropbox as base

HIDDEN = base.HIDDEN
MANIFEST = HIDDEN / "r2_backup_manifest.jsonl"
LOG = HIDDEN / "r2_backup.log"
WORKER = "https://goat-backup-upload.archibonghq.workers.dev"
PART = 50_000_000
FREE_TIER_BYTES = 10_000_000_000
WARN_BYTES = 8_000_000_000
# Restore bounds, judged before anything extracts. A real run
# day on 26 Dec 2026 was 468 MB across 5,087 files, so these
# caps sit far above a lawful backup and still stop a huge
# archive filling the caller-named scratch folder or its
# inode table. The free space check also keeps a reserve:
# the smaller of this many bytes and a tenth of free space,
# so a tiny scratch folder can still restore a tiny archive.
MAX_RESTORE_MEMBERS = 100_000
MAX_RESTORE_EXTRACTED_BYTES = 16_000_000_000
RESTORE_FREE_RESERVE_BYTES = 1_000_000_000
# Header data bounds, judged while scanning members. Pax
# extended, pax global, GNU longname and GNU longlink data
# are read into one buffer by the tar library before the
# caller sees a member to judge, so member and extracted
# caps alone cannot bound that load. One header may declare
# at most this many bytes, far above a real path or metadata
# record, and all reads during the member scan together may
# request at most the scan cap, which also bounds many small
# headers and sparse extension blocks retained while
# scanning. A real run day scan reads about 2.6 MB of header
# blocks for its 5,087 files. Member data is skipped by seek
# during the scan and is not counted here; extraction reads
# after the scan are bounded by the extracted and free space
# caps above.
MAX_RESTORE_HEADER_BYTES = 1_048_576
MAX_RESTORE_HEADER_SCAN_BYTES = 67_108_864
SETTLE_HOURS = 6
WAT = ZoneInfo("Africa/Lagos")
# Connector execute timing is variable: live on 20 Dec 2026 list
# and mint calls took 8 to 16 seconds, then passed 60. After a
# timeout the next tries errored in 0 seconds, as if the timed-out
# call still held the connector. So every call gets a 180 second
# bound and a real wait between tries.
CF_TIMEOUT = 180
CF_ATTEMPTS = 3
CF_BACKOFF = (45, 90)
# Worker upload timing: on 20 Dec 2026 the 19 Dec archive failed
# with "upload response: not json" and no HTTP status was recorded,
# so the cause was invisible and one transient reply killed the
# whole day. Uploads of the same key and bytes are idempotent, so
# a bounded retry is safe. Signature rejection still raises at
# once for the re-mint path in upload_split().
UPLOAD_ATTEMPTS = 3
UPLOAD_BACKOFF = (5, 20)


def log(m):
    """Print one log line and append it to the backup log.

    Appending is best effort: a missing log folder (clean hosted
    runner, moved hidden folder) must never mask the result being
    logged, for example turning a hostile archive refusal into a
    crash. The printed line still reaches the caller either way.
    """
    line = f"{datetime.now(timezone.utc).isoformat()} {m}"
    print(line, flush=True)
    try:
        with open(LOG, "a") as f:
            f.write(line + "\n")
    except OSError as exc:
        print(f"could not append to log: {exc}", file=sys.stderr)


def _safe_label(text):
    """Archive name or key safe to put in a log line.

    Anything outside a plain name charset becomes an underscore,
    so a crafted name cannot forge a second log line or a clean
    done marker the age check would trust.
    """
    return re.sub(r"[^A-Za-z0-9._/-]+", "_", str(text))[:120]


def _safe_error(e):
    """Error text safe to log: no token shape, no command argument."""
    text = re.sub(r"\d+\.[0-9a-f]{16,}", "<redacted>", str(e))
    text = re.sub(r"[0-9a-f]{32,}", "<redacted>", text)
    return f"{type(e).__name__}: {text[:200]}"


def cf(code, label):
    """One Cloudflare connector execute call, bounded retry.

    Three tries at CF_TIMEOUT, CF_BACKOFF between them. Timeout
    and any connector error are retryable. Mint retry is safe in
    sequence: each try rotates the secret and only the last tokens
    are used, and no upload has started yet. List is a plain read.
    A timeout followed by a fast connector error must not fail a
    day whose parts and manifest already uploaded. Each try carries
    a nonce comment inside the code: the connector rejects an
    identical execute while a timed-out one is still pending
    (live 20 Dec 2026, 0 second errors on tries two and three),
    and both mint rotation and list are safe to reissue. Logs
    carry label,
    attempt, elapsed and error class only. Connector stdout and the
    command argument never reach a log line or an exception.
    """
    nonce = time.time_ns()
    for attempt in range(1, CF_ATTEMPTS + 1):
        started = time.monotonic()
        attempt_code = code.replace(
            "{", f"{{ /*{label}-{attempt}-{nonce}*/", 1)
        try:
            r = subprocess.run(
                ["/opt/hatch/bin/cloudflare", "execute",
                 "--arguments-json",
                 json.dumps({"code": attempt_code})],
                capture_output=True, text=True, timeout=CF_TIMEOUT)
        except subprocess.TimeoutExpired:
            elapsed = round(time.monotonic() - started)
            log(f"cloudflare {label} attempt={attempt} "
                f"elapsed={elapsed}s error=TimeoutExpired")
            if attempt == CF_ATTEMPTS:
                raise RuntimeError(
                    f"cloudflare {label} timed out after "
                    f"{CF_ATTEMPTS} attempts")
            time.sleep(CF_BACKOFF[attempt - 1])
            continue
        if r.returncode:
            equivalent = "equivalent" in (r.stdout + r.stderr).lower()
            elapsed = round(time.monotonic() - started)
            log(f"cloudflare {label} attempt={attempt} "
                f"elapsed={elapsed}s error=ConnectorError "
                f"equivalent_write={equivalent}")
            if attempt < CF_ATTEMPTS:
                time.sleep(CF_BACKOFF[attempt - 1])
                continue
            raise RuntimeError(
                f"cloudflare {label} failed attempt={attempt}")
        return json.loads(json.loads(r.stdout)["content"][0]["text"])


def mint(keys):
    code = f'''async () => {{ const secret=[...crypto.getRandomValues(new Uint8Array(32))].map(b=>b.toString(16).padStart(2,"0")).join(""); await cloudflare.request({{method:"PUT",path:`/accounts/${{accountId}}/workers/scripts/goat-backup-upload/secrets`,body:{{name:"UPLOAD_SECRET",text:secret,type:"secret_text"}}}}); const exp=Math.floor(Date.now()/1000)+7200; const k=await crypto.subtle.importKey("raw",new TextEncoder().encode(secret),{{name:"HMAC",hash:"SHA-256"}},false,["sign"]); const out={{}}; for(const key of {json.dumps(keys)}){{const s=await crypto.subtle.sign("HMAC",k,new TextEncoder().encode(exp+":"+key)); out[key]=exp+"."+[...new Uint8Array(s)].map(b=>b.toString(16).padStart(2,"0")).join("")}} return out; }}'''
    return cf(code, "mint")


def upload(path, key, token):
    """PUT one part to the worker, bounded retry.

    The HTTP status is captured and logged with the attempt and a
    fixed category only. The reply body and the token never reach
    a log line or an exception. Retries cover a curl failure, a
    non-JSON reply, and a 429 or 5xx status. Signature rejection
    raises at once so upload_split() can re-mint once.
    """
    last = "unknown"
    for attempt in range(1, UPLOAD_ATTEMPTS + 1):
        r = subprocess.run(
            ["curl", "-sS", "-m", "3600", "-X", "PUT",
             "-w", "\n%{http_code}",
             WORKER + "/upload?key=" + urllib.parse.quote(key),
             "-H", "x-upload-token: " + token,
             "-H", "content-type: application/octet-stream",
             "--data-binary", "@" + str(path)],
            capture_output=True, text=True, timeout=3700)
        raw, _, status_text = r.stdout.rpartition("\n")
        status = int(status_text) if status_text.isdigit() else 0
        if "signature" in (raw + r.stderr).lower():
            raise RuntimeError("upload rejected: signature")
        body = None
        category = None
        if r.returncode:
            category = "curl_error"
        else:
            try:
                body = json.loads(raw)
            except ValueError:
                category = "not_json"
        if category is None and isinstance(body, dict) \
                and body.get("error"):
            if status == 429 or status >= 500:
                category = "worker_error"
            else:
                raise RuntimeError(
                    f"upload rejected by worker http={status}")
        if category is None and (status == 429 or status >= 500):
            category = "http_error"
        if category is None:
            return body
        last = f"{category} http={status}"
        log(f"upload {key} attempt={attempt} {last}")
        if attempt < UPLOAD_ATTEMPTS:
            time.sleep(UPLOAD_BACKOFF[attempt - 1])
    raise RuntimeError(
        f"upload failed after {UPLOAD_ATTEMPTS} attempts: {last}")


def _list_shape_summary(out):
    """Field names and counts only, safe to log on a bad shape.

    The summary names how many list items arrived, which field
    names they carried, and how many items missed each required
    field. No payload value ever reaches the summary, so the
    next shape failure is diagnosable from the log alone without
    a separate diagnostic call.
    """
    if not isinstance(out, list):
        return f"not_list:{type(out).__name__}"
    fields = {}
    missing = {"key": 0, "size": 0, "etag": 0}
    non_dict = 0
    for o in out:
        if not isinstance(o, dict):
            non_dict += 1
            continue
        for name in o:
            fields[name] = fields.get(name, 0) + 1
        for name in missing:
            if name not in o:
                missing[name] += 1
    field_text = ",".join(
        f"{name}:{fields[name]}" for name in sorted(fields))
    missing_text = ",".join(
        f"{name}:{missing[name]}" for name in sorted(missing))
    return (f"items:{len(out)} non_dict:{non_dict} "
            f"fields[{field_text}] missing[{missing_text}]")


def list_r2():
    # per_page matters: the default page is 20 objects, so at 88
    # objects the cursor loop needed five slow pages and passed
    # the 60 second connector bound on 20 Dec 2026, failing days
    # whose parts had uploaded. One 1000 page returned all 88 in
    # about 10 seconds. The cursor loop stays for larger buckets.
    # Shape is validated here: later that day a verify list came
    # back as a non-list payload with a zero return code, and
    # verify_remote crashed with a type error after the parts and
    # manifest had uploaded. A bad shape gets the same bounded
    # retry as a list error. Only field names and counts are
    # logged on a bad shape, never any payload value.
    # The remote call returns only the three fields verification
    # reads, which are the object name, its size, and its etag.
    # Returning the full object record made the reply large, and
    # on 20 Dec 2026 an approved rerun then failed the preflight
    # list three times in a row with list items that did not
    # carry every required field, so nothing uploaded that run.
    code = 'async () => { let out=[],cursor; do{const q={prefix:"goat-backup/",per_page:1000}; if(cursor)q.cursor=cursor; const r=await cloudflare.request({method:"GET",path:`/accounts/${accountId}/r2/buckets/goat-ai-bundles/objects`,query:q}); for(const o of r.result){out.push({key:o.key,size:o.size,etag:o.etag});} cursor=r.result_info&&r.result_info.cursor;}while(cursor); return out; }'
    for attempt in range(1, CF_ATTEMPTS + 1):
        out = cf(code, "list")
        if isinstance(out, list) and all(
                isinstance(o, dict) and "key" in o and "size" in o
                and "etag" in o for o in out):
            return out
        log(f"cloudflare list attempt={attempt} "
            f"error=BadShape type={type(out).__name__} "
            f"shape={_list_shape_summary(out)}")
        if attempt < CF_ATTEMPTS:
            time.sleep(CF_BACKOFF[attempt - 1])
    raise RuntimeError(
        f"cloudflare list bad shape after {CF_ATTEMPTS} attempts")


def manifest():
    d = {}
    if MANIFEST.exists():
        for line in MANIFEST.read_text().splitlines():
            try:
                e = json.loads(line)
                d[e["key"]] = e
            except (ValueError, KeyError):
                continue
    return d


def _norm_etag(etag):
    return str(etag or "").strip().strip('"')


def verify_remote(entry, objects):
    """Problems list: every part (and the manifest object, when its
    etag was recorded) must exist in the R2 list with equal size and
    etag. Empty list means verified."""
    by_key = {o["key"]: o for o in objects}
    problems = []
    checks = list(entry.get("parts") or [])
    if entry.get("manifest_etag"):
        checks.append({"key": entry["key"] + ".manifest.json",
                       "size": entry.get("manifest_size"),
                       "etag": entry["manifest_etag"]})
    if not checks:
        problems.append(f"{entry.get('key')}: no parts recorded")
    for part in checks:
        obj = by_key.get(part["key"])
        if obj is None:
            problems.append(f"{part['key']}: missing in R2 list")
            continue
        if part.get("size") is not None and int(obj["size"]) != int(part["size"]):
            problems.append(
                f"{part['key']}: size {obj['size']} != {part['size']}")
        if _norm_etag(obj.get("etag")) != _norm_etag(part.get("etag")):
            problems.append(
                f"{part['key']}: etag {obj.get('etag')} != {part.get('etag')}")
    return problems


_TOKEN_PERMISSIONS = {"put", "get", "list"}
_KEY_MATERIAL_FIELDS = {"key", "secret", "passphrase", "password",
                        "private_key", "key_material"}


def encryption_problems(enc):
    """Fail closed: AES-256-GCM only, key via the secure route only,
    a key id recorded, and no key material sitting in config."""
    if not isinstance(enc, dict) or not enc:
        return ["encryption: missing, backup would ship unencrypted"]
    problems = []
    if enc.get("algorithm") != "aes-256-gcm":
        problems.append("encryption: algorithm must be aes-256-gcm")
    if enc.get("key_source") != "secure-vault":
        problems.append(
            "encryption: key_source must be secure-vault, the only "
            "approved key route")
    if not str(enc.get("key_id") or "").strip():
        problems.append("encryption: key_id missing")
    leaked = sorted(_KEY_MATERIAL_FIELDS & set(enc))
    if leaked:
        problems.append(
            f"encryption: key material fields present {leaked}, "
            "keys never sit in config or manifests")
    return problems


def validate_backup_config(config):
    """Bucket and prefix split with scoped tokens (Q73 shape).

    Backups, bundles and uploads each get their own bucket, a
    non-overlapping prefix, and a token scoped to that one bucket
    with no delete or admin right, a short life, and presigned GET
    capped at 900 seconds. One shared bucket fails, as the live
    single-bucket layout does today until the split is provisioned.
    """
    if not isinstance(config, dict):
        return ["config: not an object"]
    problems = encryption_problems(config.get("encryption"))
    buckets = config.get("buckets")
    if not isinstance(buckets, dict):
        return problems + ["buckets: missing"]
    for role in ("backups", "bundles", "uploads"):
        if role not in buckets:
            problems.append(f"buckets: {role} missing")
    names = [str(v.get("bucket") or "") for v in buckets.values()
             if isinstance(v, dict)]
    if len(names) != len(set(names)) or not all(names):
        problems.append("buckets: bucket names must be distinct and set")
    prefixes = []
    for role, spec in sorted(buckets.items()):
        if not isinstance(spec, dict):
            problems.append(f"{role}: not an object")
            continue
        prefix = str(spec.get("prefix") or "")
        prefixes.append(prefix)
        if not prefix or "*" in prefix or prefix.startswith("/"):
            problems.append(f"{role}: prefix must be a plain prefix")
        token = spec.get("token") or {}
        if token.get("bucket") != spec.get("bucket"):
            problems.append(f"{role}: token not scoped to its bucket")
        perms = set(token.get("permissions") or [])
        if not perms or not perms <= _TOKEN_PERMISSIONS:
            problems.append(
                f"{role}: token permissions {sorted(perms)} exceed "
                "put/get/list, delete and admin are refused")
        ttl = token.get("ttl_seconds")
        if not isinstance(ttl, int) or not 0 < ttl <= 7200:
            problems.append(f"{role}: token ttl_seconds must be 1..7200")
        presign = token.get("presign_get_seconds")
        if not isinstance(presign, int) or not 0 < presign <= 900:
            problems.append(
                f"{role}: presign_get_seconds must be 1..900")
    for i, a in enumerate(prefixes):
        for b in prefixes[i + 1:]:
            if a and b and (a.startswith(b) or b.startswith(a)):
                problems.append(f"prefixes overlap: {a} and {b}")
    return problems


def restore_manifest_problems(entry, objects, require_encryption=False):
    """Judge a restore before any download: manifest shape, part
    order, sizes and hashes, encryption metadata, and the object
    list must all agree. Downloads nothing, extracts nothing."""
    if not isinstance(entry, dict):
        return ["manifest: not an object"]
    problems = []
    key = str(entry.get("key") or "")
    if not key.startswith("goat-backup/") or ".." in key:
        problems.append(f"{key}: outside the goat-backup/ prefix")
    if not re.fullmatch(r"[0-9a-f]{64}", str(entry.get("sha256") or "")):
        problems.append(f"{key}: whole-file sha256 missing or malformed")
    parts = entry.get("parts") or []
    if not parts:
        problems.append(f"{key}: no parts recorded")
    part_keys = [str(p.get("key") or "") for p in parts]
    if len(part_keys) != len(set(part_keys)):
        problems.append(f"{key}: duplicate part keys")
    expected = ([key] if len(parts) == 1 and part_keys == [key]
                else [f"{key}.part{i:03d}" for i in range(len(parts))])
    if parts and part_keys != expected:
        problems.append(f"{key}: parts out of order or misnamed")
    sizes = [p.get("size") for p in parts]
    if not all(isinstance(x, int) and x >= 0 for x in sizes):
        problems.append(f"{key}: part size missing or malformed")
    elif entry.get("size") != sum(sizes):
        problems.append(
            f"{key}: size {entry.get('size')} != parts sum {sum(sizes)}")
    for part in parts:
        if not re.fullmatch(r"[0-9a-f]{64}",
                            str(part.get("sha256") or "")):
            problems.append(f"{part.get('key')}: sha256 malformed")
    if require_encryption or entry.get("encryption") is not None:
        problems += encryption_problems(entry.get("encryption"))
    problems += verify_remote(entry, objects)
    return problems


def restore_check(key, require_encryption=False):
    """List-only restore check. No download, no extract."""
    entry = manifest().get(key)
    if entry is None:
        log(f"restore-check FAIL {key}: no local manifest entry")
        return 1
    problems = restore_manifest_problems(
        entry, list_r2(), require_encryption=require_encryption)
    if problems:
        log(f"restore-check FAIL {key}: " + "; ".join(problems))
        return 1
    log(f"restore-check ok {key} size={entry['size']} "
        f"parts={len(entry.get('parts') or [])} "
        "list-only, nothing downloaded")
    return 0


def download_part(key, token, dest):
    """GET one part from the worker into dest. Token never logged."""
    r = subprocess.run(
        ["curl", "-sS", "-m", "3600", "-f",
         WORKER + "/download?key=" + urllib.parse.quote(key),
         "-H", "x-upload-token: " + token,
         "-o", str(dest)],
        capture_output=True, text=True, timeout=3700)
    if r.returncode:
        raise RuntimeError(f"download failed {key} curl={r.returncode}")


def restore_download(key, out_dir):
    """Real restore drill: download, join, verify, extract.

    Judges the manifest against the live object list first, so a
    bad shape downloads nothing. Parts join in manifest order;
    every part hash and the whole-file hash must match before
    anything is extracted. A .tar.xz archive extracts into
    out_dir with the data filter, which refuses absolute paths
    and links outside the folder. Any other key lands as the
    joined file inside out_dir. Live data is never touched.
    """
    import tarfile
    entry = manifest().get(key)
    if entry is None:
        log(f"restore-download FAIL {key}: no local manifest entry")
        return 1
    problems = restore_manifest_problems(entry, list_r2())
    if problems:
        log(f"restore-download FAIL {key}: " + "; ".join(problems))
        return 1
    if encryption_problems(entry.get("encryption")):
        # Named limit, never a pass: the archive bytes are readable
        # by anyone who can read the bucket until encryption is
        # provisioned and recorded in the manifest.
        log(f"restore-download warning {key}: unencrypted archive, "
            "encryption not recorded in manifest")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    parts = entry["parts"]
    joined = out_dir / Path(key).name
    downloads = [out_dir / (Path(p["key"]).name + ".download")
                 for p in parts]
    for path in [joined, *downloads]:
        if path.exists() or path.is_symlink():
            log(f"restore-download FAIL {key}: target {_safe_label(path.name)!r:.120} "
                "already exists, restore refused, nothing overwritten")
            return 1
    tokens = mint([p["key"] for p in parts])
    with open(joined, "wb") as out:
        for part in parts:
            tmp = out_dir / (Path(part["key"]).name + ".download")
            download_part(part["key"], tokens[part["key"]], tmp)
            data = tmp.read_bytes()
            tmp.unlink()
            if len(data) != part["size"] or \
                    hashlib.sha256(data).hexdigest() != part["sha256"]:
                log(f"restore-download FAIL {part['key']}: "
                    "part size or sha256 mismatch")
                joined.unlink(missing_ok=True)
                return 1
            out.write(data)
    if joined.stat().st_size != entry["size"] or \
            base.sha256_file(joined) != entry["sha256"]:
        log(f"restore-download FAIL {key}: whole-file sha256 mismatch")
        joined.unlink(missing_ok=True)
        return 1
    log(f"restore-download ok {key} size={entry['size']} "
        f"parts={len(parts)} sha256={entry['sha256']}")
    if key.endswith(".tar.xz"):
        if _extract_tar_xz(joined, out_dir, key,
                           "restore-download") is None:
            joined.unlink(missing_ok=True)
            return 1
    return 0


class _HeaderBoundError(Exception):
    """Archive header data over a restore bound."""


class _HeaderBoundReader:
    """Decompressed archive reader bounding scan reads.

    While scanning is true, every read the tar library makes
    is header data: a 512 byte header block, one padded
    buffer for pax or GNU longname or longlink data, or a
    512 byte sparse extension block. Member data is skipped
    by seek, never read. A single read over the header cap
    refuses before the buffer is loaded, and scan reads
    together refuse over the scan cap. After the scan the
    caller turns scanning off and extraction reads member
    data, already bounded by the extracted caps.
    """

    def __init__(self, raw):
        self._raw = raw
        self.scanning = True
        self.scan_bytes = 0
        self.problem = None

    def read(self, size=-1):
        if self.scanning:
            if size is None or size < 0 or \
                    size > MAX_RESTORE_HEADER_BYTES + 511:
                self.problem = (
                    "declares a header over "
                    f"{MAX_RESTORE_HEADER_BYTES} bytes")
                raise _HeaderBoundError(self.problem)
            self.scan_bytes += size
            if self.scan_bytes > MAX_RESTORE_HEADER_SCAN_BYTES:
                self.problem = (
                    "declares over "
                    f"{MAX_RESTORE_HEADER_SCAN_BYTES} header "
                    "scan bytes")
                raise _HeaderBoundError(self.problem)
        return self._raw.read(size)

    def seek(self, offset, whence=0):
        return self._raw.seek(offset, whence)

    def tell(self):
        return self._raw.tell()

    def readable(self):
        return True

    def seekable(self):
        return True

    def close(self):
        self._raw.close()


def _extract_tar_xz(archive, out_dir, label, prefix):
    """Judge every member, then extract into out_dir only.

    Returns the member count on success, None on any refusal.
    Nothing partial extracts on a refusal, existing targets are
    never overwritten, and the archive file itself is never
    deleted here. The caller owns the archive.
    """
    import lzma
    import tarfile
    label = _safe_label(label)
    # Judge every member before extracting any, so a hostile
    # member refuses the whole restore cleanly by name with
    # nothing partial extracted. The data filter alone raises
    # an uncaught exception part-way through extraction and
    # silently sanitises absolute member names into success.
    reader = None
    try:
        reader = _HeaderBoundReader(lzma.LZMAFile(archive, "rb"))
        with tarfile.open(fileobj=reader, mode="r:") as tf:
            # Read members one at a time and judge the bounds
            # as they arrive, so an archive over a cap refuses
            # before extraction. The reader bounds header data
            # the tar library loads during this scan, so the
            # scan never loads without limit.
            members = []
            extracted = 0
            over = None
            while True:
                member = tf.next()
                if member is None:
                    break
                members.append(member)
                if len(members) > MAX_RESTORE_MEMBERS:
                    over = (f"has over {MAX_RESTORE_MEMBERS} "
                            "members")
                    break
                if member.size < 0:
                    over = "declares a negative member size"
                    break
                if member.isfile():
                    extracted += member.size
                    if extracted > MAX_RESTORE_EXTRACTED_BYTES:
                        over = ("declares over "
                                f"{MAX_RESTORE_EXTRACTED_BYTES} "
                                "extracted bytes")
                        break
            if over is None:
                try:
                    free = shutil.disk_usage(out_dir).free
                except OSError:
                    over = "free space cannot be judged"
                else:
                    reserve = min(RESTORE_FREE_RESERVE_BYTES,
                                  free // 10)
                    if extracted > free - reserve:
                        over = (f"declares {extracted} extracted "
                                f"bytes with {free} free and a "
                                f"{reserve} byte reserve kept")
            if over is not None:
                log(f"{prefix} FAIL {label}: archive {over}, "
                    "restore refused, nothing extracted")
                return None
            hostile = None
            for member in members:
                if member.name.startswith("/") or \
                        ".." in member.name.split("/"):
                    hostile = member.name
                    break
            if hostile is not None:
                log(f"{prefix} FAIL {label}: hostile "
                    f"archive member {_safe_label(hostile)!r:.120} refused, "
                    "nothing extracted")
                return None
            # Simulate the member sequence before extracting
            # any member. The clash check below judges targets
            # against the folder as it is now, so it cannot see
            # a link an earlier member creates, a duplicate
            # target, or a hardlink aliasing a pre-existing
            # file. Refuse those by name, nothing extracted.
            # Lawful shapes stay lawful: a directory member on
            # a directory an earlier member made or implied, a
            # symlink no later member writes through, and a
            # hardlink to an earlier regular member.
            def norm(name):
                return tuple(p for p in name.split("/")
                             if p not in ("", "."))
            seen = {}
            regular = set()
            sequence = None
            for member in members:
                parts = norm(member.name)
                if not parts:
                    continue
                for i in range(1, len(parts)):
                    parent_kind = seen.get(parts[:i])
                    if parent_kind == "symlink":
                        sequence = (member.name, "travels through "
                                    "an earlier symlink member")
                        break
                    if parent_kind not in (None, "dir",
                                           "implicit"):
                        sequence = (member.name, "travels through "
                                    "an earlier non-directory "
                                    "member")
                        break
                if sequence is not None:
                    break
                kind = ("dir" if member.isdir() else
                        "symlink" if member.issym() else
                        "hardlink" if member.islnk() else
                        "file" if member.isfile() else "other")
                prior = seen.get(parts)
                if prior is not None and not (
                        kind == "dir"
                        and prior in ("dir", "implicit")):
                    sequence = (member.name, "duplicates an "
                                "earlier member target")
                    break
                if kind == "hardlink" and \
                        norm(member.linkname) not in regular:
                    sequence = (member.name, "hardlink does not "
                                "point at an earlier regular "
                                "member")
                    break
                for i in range(1, len(parts)):
                    seen.setdefault(parts[:i], "implicit")
                seen[parts] = kind
                if kind == "file":
                    regular.add(parts)
            if sequence is not None:
                log(f"{prefix} FAIL {label}: hostile "
                    f"archive member {_safe_label(sequence[0])!r:.120} refused, "
                    f"{sequence[1]}, nothing extracted")
                return None
            targets = [out_dir / m.name for m in members]
            # Refuse before extracting anything when a target
            # already exists, except a directory member landing
            # on a real directory. A pre-existing file or link
            # parent also refuses, so extraction can never
            # overwrite first and fail part-way.
            clash = None
            for member, target in zip(members, targets):
                if target.exists() or target.is_symlink():
                    if not (member.isdir()
                            and target.is_dir()
                            and not target.is_symlink()):
                        clash = member.name
                        break
                parent = target.parent
                while parent != out_dir and \
                        out_dir in parent.parents:
                    if parent.exists() or parent.is_symlink():
                        if parent.is_symlink() or \
                                not parent.is_dir():
                            clash = member.name
                            break
                    parent = parent.parent
                if clash is not None:
                    break
            if clash is not None:
                log(f"{prefix} FAIL {label}: target "
                    f"{_safe_label(clash)!r:.120} already exists, restore "
                    "refused, nothing extracted")
                return None
            for member in members:
                try:
                    tarfile.data_filter(member, str(out_dir))
                except (tarfile.FilterError, OSError):
                    hostile = member.name
                    break
            if hostile is not None:
                log(f"{prefix} FAIL {label}: hostile "
                    f"archive member {_safe_label(hostile)!r:.120} refused, "
                    "nothing extracted")
                return None
            preexisting = {t for t in targets
                           if t.exists() or t.is_symlink()}
            implicit = set()
            for target in targets:
                parent = target.parent
                while parent != out_dir and \
                        out_dir in parent.parents:
                    if not (parent.exists()
                            or parent.is_symlink()):
                        implicit.add(parent)
                    parent = parent.parent
            reader.scanning = False
            try:
                tf.extractall(out_dir, members=members,
                              filter="data")
            except (tarfile.TarError, EOFError, OSError,
                    lzma.LZMAError) as exc:
                for target in targets:
                    if target in preexisting:
                        continue
                    if not (target.is_dir()
                            and not target.is_symlink()):
                        target.unlink(missing_ok=True)
                dirs = {t for t in targets
                        if t not in preexisting} | implicit
                for path in sorted(dirs,
                                   key=lambda p: len(p.parts),
                                   reverse=True):
                    if path.is_dir() and not path.is_symlink():
                        try:
                            path.rmdir()
                        except OSError:
                            pass
                raise
    except _HeaderBoundError:
        log(f"{prefix} FAIL {label}: archive {reader.problem}, "
            "restore refused, nothing extracted")
        return None
    except (tarfile.TarError, EOFError, OSError,
            lzma.LZMAError) as exc:
        log(f"{prefix} FAIL {label}: unreadable archive "
            f"({type(exc).__name__}), restore refused")
        return None
    finally:
        if reader is not None:
            reader.close()
    log(f"{prefix} extracted {label} files={len(members)} "
        f"into {out_dir}")
    return len(members)


def restore_drill_local(archive, out_dir, expected_sha256=""):
    """Restore drill on a local archive. No credential is used.

    The archive stays on disk whatever happens. A malformed or
    mismatched sha256, a missing file, a name that is not
    .tar.xz, an archive inside the output folder, a hostile
    member, or an existing target all refuse with nothing
    extracted and nothing overwritten.
    """
    archive = Path(archive)
    out_dir = Path(out_dir)
    label = _safe_label(archive.name)
    if not archive.is_file() or archive.is_symlink():
        log(f"restore-drill-local FAIL {label}: no such archive file")
        return 1
    if not archive.name.endswith(".tar.xz"):
        log(f"restore-drill-local FAIL {label}: not a .tar.xz archive")
        return 1
    if expected_sha256 and not re.fullmatch(
            r"[0-9a-f]{64}", expected_sha256):
        log(f"restore-drill-local FAIL {label}: sha256 malformed")
        return 1
    sha = base.sha256_file(archive)
    if expected_sha256 and sha != expected_sha256:
        log(f"restore-drill-local FAIL {label}: sha256 mismatch, "
            "nothing extracted")
        return 1
    out_dir.mkdir(parents=True, exist_ok=True)
    if archive.resolve().parent == out_dir.resolve() or \
            out_dir.resolve() in archive.resolve().parents:
        log(f"restore-drill-local FAIL {label}: archive sits inside "
            "the output folder, drill refused")
        return 1
    count = _extract_tar_xz(archive, out_dir, label,
                            "restore-drill-local")
    if count is None:
        return 1
    log(f"restore-drill-local ok {label} size={archive.stat().st_size} "
        f"sha256={sha} files={count} into {out_dir}")
    return 0



def upload_split(path, key, extra=None, encryption=None):
    if os.environ.get("GOAT_BACKUP_REQUIRE_ENCRYPTION") == "1":
        problems = encryption_problems(encryption)
        if problems:
            raise RuntimeError(
                "refusing upload, encryption required: "
                + "; ".join(problems))
    elif encryption is not None:
        problems = encryption_problems(encryption)
        if problems:
            raise RuntimeError(
                "refusing upload, bad encryption metadata: "
                + "; ".join(problems))
    size = path.stat().st_size
    sha = base.sha256_file(path)
    if size <= PART:
        keys = [key]
        parts = [(path, size, sha)]
    else:
        parts, keys = [], []
        with open(path, "rb") as f:
            i = 0
            while True:
                data = f.read(PART)
                if not data:
                    break
                p = base.STAGING / f"{path.name}.part{i:03d}"
                p.write_bytes(data)
                k = f"{key}.part{i:03d}"
                keys.append(k)
                parts.append((p, len(data), hashlib.sha256(data).hexdigest()))
                i += 1
    all_keys = keys + [key + ".manifest.json"]
    tokens = mint(all_keys)
    reminted = False

    def upload_once(path_, key_):
        nonlocal tokens, reminted
        try:
            return upload(path_, key_, tokens[key_])
        except RuntimeError as e:
            if "signature" not in str(e).lower() or reminted:
                raise
            reminted = True
            log(f"upload signature failure {key_}: re-minting once")
            tokens = mint(all_keys)
            return upload(path_, key_, tokens[key_])

    results = []
    for (p, sz, psha), k in zip(parts, keys):
        r = upload_once(p, k)
        log(f"uploaded {k} size={r['size']} etag={r['etag']}")
        if int(r["size"]) != sz:
            raise RuntimeError(f"{k}: worker size {r['size']} != local {sz}")
        results.append({"key": k, "size": sz, "sha256": psha,
                        "etag": _norm_etag(r["etag"])})
        if p != path:
            p.unlink()
    man = {"key": key, "size": size, "sha256": sha, "parts": results,
           "ts": datetime.now(timezone.utc).isoformat()}
    if encryption is not None:
        man["encryption"] = {k: encryption[k] for k in
                             ("algorithm", "key_source", "key_id")}
    if extra:
        man.update(extra)
    mp = base.STAGING / (key.replace("/", "_") + ".manifest.json")
    mp.write_text(json.dumps(man, indent=2))
    r = upload_once(mp, key + ".manifest.json")
    log(f"uploaded {key}.manifest.json etag={r['etag']}")
    man["manifest_size"] = mp.stat().st_size
    man["manifest_etag"] = _norm_etag(r["etag"])
    problems = verify_remote(man, list_r2())
    if problems:
        raise RuntimeError("R2 verify failed: " + "; ".join(problems))
    log(f"verified {key} parts={len(results)} size={size} sha256={sha}")
    with open(MANIFEST, "a") as f:
        f.write(json.dumps(man) + "\n")
    return man


def compress_day_reuse(day, total, latest):
    """Reuse a staged day archive when hash and source still match.

    A mint failure leaves the archive in staging. The sidecar records
    its sha256 plus the source folder fingerprint at compression
    time. Reuse needs both to still match, so a changed day or a
    damaged archive recompresses. No sidecar means recompress.
    """
    out = base.STAGING / f"{day}.tar.xz"
    sidecar = base.STAGING / f"{day}.tar.xz.sha256.json"
    if out.exists() and sidecar.exists():
        try:
            side = json.loads(sidecar.read_text())
        except ValueError:
            side = {}
        if (side.get("total") == total and side.get("latest") == latest
                and side.get("size") == out.stat().st_size
                and side.get("sha256") == base.sha256_file(out)):
            log(f"reuse staged {day} size={side['size']} "
                f"sha256={side['sha256']}")
            return out, side["size"], side["sha256"]
    out, sz, sha = base.compress_day(day, "1", False)
    sidecar.write_text(json.dumps(
        {"sha256": sha, "size": sz, "total": total, "latest": latest}))
    return out, sz, sha


DB_KEY = "goat-backup/goat_history.db.xz"


def _db_source_sidecar_path():
    return HIDDEN / "db_snapshot_source.json"


def _write_db_source_sidecar(stat, snapshot_sha):
    _db_source_sidecar_path().write_text(json.dumps({
        "source_size": stat.st_size,
        "source_mtime_ns": stat.st_mtime_ns,
        "source_sha256": base.sha256_file(base.DB_PATH),
        "snapshot_sha256": snapshot_sha}))


def db_snapshot_skip(man, force=False):
    """True when R2 already holds a snapshot of the current DB.

    Rebuilding means VACUUM INTO plus xz over a multi-gigabyte
    file. On 23 and 24 Dec 2026 that silent stage took about 31
    and 20 minutes for a database unchanged since 20 Dec, with an
    identical snapshot hash both days, and on 25 Dec it outlived
    the worker limit and killed the run before the repo bundle
    and final list. Skip when the source fingerprint matches the
    sidecar recorded at the last verified upload. With no
    sidecar, skip when the source file is older than the
    verified manifest entry, because that upload already copied
    the current source, and seed the sidecar from the source
    hash. Any doubt rebuilds. --force always rebuilds.
    """
    entry = man.get(DB_KEY)
    if force or not entry or not base.DB_PATH.exists():
        return False
    stat = base.DB_PATH.stat()
    side = {}
    try:
        side = json.loads(_db_source_sidecar_path().read_text())
    except (OSError, ValueError):
        side = {}
    if side.get("snapshot_sha256") == entry.get("sha256"):
        if (side.get("source_size") == stat.st_size
                and side.get("source_mtime_ns") == stat.st_mtime_ns):
            log("skip db snapshot: source fingerprint matches "
                "verified upload")
            return True
        if side.get("source_sha256") == base.sha256_file(
                base.DB_PATH):
            _write_db_source_sidecar(stat, entry["sha256"])
            log("skip db snapshot: source hash matches verified "
                "upload")
            return True
        return False
    try:
        uploaded = datetime.fromisoformat(entry["ts"]).timestamp()
    except (KeyError, TypeError, ValueError):
        return False
    if stat.st_mtime <= uploaded:
        _write_db_source_sidecar(stat, entry["sha256"])
        log("skip db snapshot: source unchanged since verified "
            f"upload {entry['ts']}")
        return True
    return False


def preflight():
    """Prove the connector path answers before any compression."""
    objects = list_r2()
    log(f"preflight ok objects={len(objects)}")
    return objects


def engine_snapshot(repo, head):
    """Tar.xz of git archive at head. Refuses a stale or dirty tree."""
    repo = Path(repo)
    def git(*args):
        r = subprocess.run(["git", "-C", str(repo), *args],
                           capture_output=True, text=True, timeout=120)
        if r.returncode:
            raise RuntimeError(f"git {' '.join(args)}: {r.stderr[-500:]}")
        return r.stdout.strip()
    actual = git("rev-parse", "HEAD")
    if actual != head:
        raise RuntimeError(f"repo HEAD {actual} != requested {head}")
    dirty = git("status", "--porcelain", "--untracked-files=no")
    if dirty:
        raise RuntimeError("tracked files dirty, refusing snapshot: "
                           + dirty[:500])
    out = base.STAGING / f"goat-engine-{head[:12]}.tar.xz"
    with open(out, "wb") as fh:
        tar = subprocess.Popen(["git", "-C", str(repo), "archive",
                                "--format=tar", head],
                               stdout=subprocess.PIPE)
        xz = subprocess.Popen(["xz", "-1", "-c"], stdin=tar.stdout,
                              stdout=fh)
        tar.stdout.close()
        xz.wait()
        tar.wait()
    if tar.returncode or xz.returncode:
        raise RuntimeError(f"archive failed tar={tar.returncode} xz={xz.returncode}")
    key = f"goat-backup/engine/goat-engine-{head[:12]}.tar.xz"
    log(f"engine snapshot {out} size={out.stat().st_size} head={head}")
    man = upload_split(out, key, extra={
        "snapshot_kind": "engine-final",
        "repo_head_sha": head,
    })
    out.unlink(missing_ok=True)
    return man


_EXCLUDE_PARTS = {"worktrees", "~", "node_modules", "__pycache__",
                  ".git", "backup-staging"}
_EXCLUDE_SUFFIXES = (".pem", ".key", ".p12", ".lock")


def _backup_excluded(rel):
    """True for secrets and junk that must never enter a backup."""
    parts = Path(rel).parts
    name = parts[-1].lower() if parts else ""
    if any(p in _EXCLUDE_PARTS for p in parts):
        return True
    if name == ".env" or name.startswith(".env."):
        return True
    if "credential" in name or "secret" in name or name.startswith("id_"):
        return True
    return name.endswith(_EXCLUDE_SUFFIXES)


def repo_bundle_key(day, head):
    return f"goat-backup/repo/{day}-{head[:12]}.tar.xz"


def _lfs_diff_excludes(repo):
    """Pathspec excludes for git-lfs paths in .gitattributes.

    git diff invokes the lfs clean filter on those paths. Where
    git-lfs is not installed that kills the whole repo bundle
    (25 Dec 2026, the 176MB golden-master corpus file), and
    where it is installed the patch would carry the full binary
    content. LFS content restores from the git bundle refs and
    the LFS store, so the dirty patch excludes those paths and
    names the exclusion in its header.
    """
    excludes = []
    try:
        lines = (Path(repo) / ".gitattributes").read_text().splitlines()
    except OSError:
        return excludes
    for line in lines:
        parts = line.split()
        if len(parts) < 2 or parts[0].startswith("#"):
            continue
        if "filter=lfs" in parts[1:]:
            pattern = parts[0]
            magic = "exclude,glob" if any(
                c in pattern for c in "*?[") else "exclude"
            excludes.append(f":({magic}){pattern}")
    return excludes


def repo_bundle(repo, day):
    """Daily repo plus live-data bundle, uploaded to R2.

    Contents: git bundle of all refs (full history, restores any past
    commit), dirty tracked patch, untracked files minus secrets and
    junk, and small live pipeline state JSONs. Secrets never included:
    .env files, credentials, keys are excluded by _backup_excluded.

    The bundle binds fetched origin main, never the local checkout
    head alone: origin main is fetched into its remote-tracking ref
    only, so the shared checkout branch and files never move. A
    fetch failure, a missing origin main ref, or a finished bundle
    without the fetched sha refuses by name and uploads nothing, so
    the caller reports a named partial backup instead of success
    with a stale bundle. Local HEAD still describes the dirty patch
    and untracked list, and both heads are recorded.
    """
    import tarfile
    repo = Path(repo)
    def git(*args):
        r = subprocess.run(["git", "-C", str(repo), *args],
                           capture_output=True, text=True, timeout=600)
        if r.returncode:
            raise RuntimeError(f"git {' '.join(args)}: {r.stderr[-500:]}")
        return r.stdout
    try:
        git("fetch", "origin",
            "+refs/heads/main:refs/remotes/origin/main")
        origin_main = git("rev-parse",
                          "refs/remotes/origin/main").strip()
    except RuntimeError:
        # No git stderr here: a remote address can carry credentials.
        raise RuntimeError(
            "repo bundle refused: origin main not fetched, "
            "refusing stale head") from None
    head = git("rev-parse", "HEAD").strip()
    key = repo_bundle_key(day, origin_main)
    if key in manifest():
        log(f"skip repo bundle {key} in manifest")
        return None
    stage = base.STAGING / f"repo-bundle-{day}"
    stage.mkdir(parents=True, exist_ok=True)
    bundle = stage / "goat-engine.bundle"
    bundle.unlink(missing_ok=True)
    git("bundle", "create", str(bundle), "--all")
    listed = {line.split()[0] for line in
              git("bundle", "list-heads", str(bundle)).splitlines()
              if line.split()}
    if origin_main not in listed:
        raise RuntimeError(
            f"repo bundle refused: bundle missing origin main "
            f"{origin_main}, refusing upload")
    (stage / "HEAD.txt").write_text(head + "\n")
    (stage / "ORIGIN-MAIN.txt").write_text(origin_main + "\n")
    excludes = _lfs_diff_excludes(repo)
    patch = git("diff", "HEAD", "--", ".", *excludes)
    if excludes:
        patch = ("# git-lfs paths excluded from this dirty patch: "
                 + ", ".join(excludes) + "\n" + patch)
    (stage / "dirty.patch").write_text(patch)
    untracked = [p for p in git(
        "ls-files", "--others", "--exclude-standard").splitlines()
        if p and not _backup_excluded(p)]
    (stage / "untracked-list.txt").write_text("\n".join(untracked) + "\n")
    live = []
    for p in sorted(HIDDEN.glob("*.json")):
        if p.stat().st_size < 20_000_000 and not _backup_excluded(p.name):
            live.append(p)
    out = base.STAGING / f"repo-{day}-{origin_main[:12]}.tar.xz"
    with tarfile.open(out, "w:xz", preset=1) as tar:
        for p in sorted(stage.iterdir()):
            tar.add(p, arcname=f"repo/{p.name}")
        for rel in untracked:
            src = repo / rel
            if src.is_file() and src.stat().st_size < 50_000_000:
                tar.add(src, arcname=f"untracked/{rel}")
        for p in live:
            tar.add(p, arcname=f"live-state/{p.name}")
    log(f"repo bundle {out} size={out.stat().st_size} head={head} "
        f"origin_main={origin_main} untracked={len(untracked)} "
        f"live_state={len(live)}")
    man = upload_split(out, key, extra={
        "snapshot_kind": "repo-bundle-daily",
        "repo_head_sha": head,
        "origin_main_sha": origin_main,
        "backup_day": day,
    })
    out.unlink(missing_ok=True)
    return man


def verify_only():
    entries = manifest()
    if not entries:
        log("verify-only: no local manifest entries")
        return 1
    objects = list_r2()
    total = sum(o["size"] for o in objects)
    failed = []
    for key, entry in sorted(entries.items()):
        problems = verify_remote(entry, objects)
        if problems:
            failed.append(key)
            log(f"verify FAIL {key}: " + "; ".join(problems))
        else:
            log(f"verify ok {key} size={entry['size']} "
                f"parts={len(entry.get('parts') or [])}")
    log(f"R2 goat-backup objects={len(objects)} total_bytes={total} "
        f"free_tier_bytes={FREE_TIER_BYTES}")
    if total >= WARN_BYTES:
        log(f"WARN R2 goat-backup total {total} >= {WARN_BYTES}: "
            "retention decision needed, nothing pruned")
    return 1 if failed else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only-days", default="")
    ap.add_argument("--skip-db", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--verify-only", action="store_true")
    ap.add_argument("--restore-check", default="")
    ap.add_argument("--restore-download", default="")
    ap.add_argument("--restore-drill-local", default="")
    ap.add_argument("--sha256", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--require-encryption", action="store_true")
    ap.add_argument("--engine-snapshot", action="store_true")
    ap.add_argument("--engine-repo", default="")
    ap.add_argument("--engine-head", default="")
    ap.add_argument("--repo-bundle-only", action="store_true")
    ap.add_argument("--repo", default=str(
        Path.home() / "workspace" / "goat-engine"))
    a = ap.parse_args()
    base.STAGING.mkdir(parents=True, exist_ok=True)
    HIDDEN.mkdir(parents=True, exist_ok=True)
    read_only = (a.verify_only or bool(a.restore_check)
                 or bool(a.restore_drill_local))
    lock_path = HIDDEN / "backup_to_r2.lock"
    lock = open(lock_path, "a+")
    try:
        fcntl.flock(lock, (fcntl.LOCK_SH if read_only else fcntl.LOCK_EX)
                    | fcntl.LOCK_NB)
    except OSError:
        lock.seek(0)
        holder = lock.read().strip()[:120]
        log(f"lock held holder={holder or 'unknown'}: doing nothing")
        return 3
    if not read_only:
        lock.seek(0); lock.truncate()
        lock.write(f"pid={os.getpid()} started="
                   f"{datetime.now(timezone.utc).isoformat()}")
        lock.flush()
    if a.verify_only:
        return verify_only()
    if a.restore_check:
        return restore_check(a.restore_check,
                             require_encryption=a.require_encryption)
    if a.restore_drill_local:
        if not a.out:
            log("FAIL restore drill local: --out <dir> required")
            return 2
        try:
            return restore_drill_local(a.restore_drill_local, a.out,
                                       a.sha256)
        except Exception as e:
            log(f"FAIL restore drill local: {_safe_error(e)}")
            return 1
    if a.restore_download:
        if not a.out:
            log("FAIL restore download: --out <dir> required")
            return 2
        try:
            return restore_download(a.restore_download, a.out)
        except Exception as e:
            log(f"FAIL restore download: {_safe_error(e)}")
            return 1
    if not read_only:
        try:
            preflight()
        except Exception as e:
            log(f"FAIL preflight: {_safe_error(e)}")
            return 1
    if a.engine_snapshot:
        if not a.engine_repo or not a.engine_head:
            log("FAIL engine snapshot: --engine-repo and --engine-head required")
            return 2
        try:
            man = engine_snapshot(a.engine_repo, a.engine_head)
        except Exception as e:
            log(f"FAIL engine snapshot: {_safe_error(e)}")
            return 1
        log(f"done engine snapshot key={man['key']} size={man['size']} "
            f"sha256={man['sha256']} repo_head_sha={man['repo_head_sha']}")
        return 0
    if a.repo_bundle_only:
        try:
            man = repo_bundle(a.repo,
                              datetime.now(WAT).date().isoformat())
            log(f"done repo bundle {man['key'] if man else 'skipped'}")
            return 0
        except Exception as e:
            log(f"FAIL repo bundle: {_safe_error(e)}")
            return 1
    man = manifest()
    only = {x.strip() for x in a.only_days.split(",") if x.strip()}
    uploaded, failed = [], []
    today_wat = datetime.now(WAT).date()
    days = sorted(p.name for p in base.RUNS_ROOT.iterdir()
                  if p.is_dir() and len(p.name) == 10)
    for day in days:
        if only and day not in only:
            continue
        try:
            day_date = date.fromisoformat(day)
        except ValueError:
            continue
        if day_date >= today_wat:
            continue
        key = f"goat-backup/runs/{day}.tar.xz"
        if key in man and not a.force:
            continue
        total, latest = base.folder_fingerprint(base.RUNS_ROOT / day)
        if (time.time() - latest) / 3600 < SETTLE_HOURS:
            log(f"skip {day} not settled")
            continue
        try:
            out, sz, sha = compress_day_reuse(day, total, latest)
            log(f"compressed {day} {sz} sha256={sha}")
            upload_split(out, key)
            out.unlink(missing_ok=True)
            (base.STAGING / f"{day}.tar.xz.sha256.json").unlink(
                missing_ok=True)
            uploaded.append(day)
        except Exception as e:
            log(f"FAIL {day}: {_safe_error(e)}")
            failed.append(day)
    # Repo bundle before the DB snapshot: the snapshot is the
    # slowest stage, so a worker limit killing it must not also
    # lose the day's repo bundle (25 Dec 2026).
    try:
        if repo_bundle(a.repo, today_wat.isoformat()):
            uploaded.append("repo-bundle")
    except Exception as e:
        log(f"FAIL repo bundle: {_safe_error(e)}")
        failed.append("repo-bundle")
    if not a.skip_db:
        try:
            if db_snapshot_skip(man, force=a.force):
                pass
            else:
                before = base.DB_PATH.stat()
                log(f"db snapshot building source_size="
                    f"{before.st_size}")
                started = time.monotonic()
                out, sz, sha = base.build_db_snapshot("1")
                log(f"db snapshot {sz} sha256={sha} "
                    f"elapsed={round(time.monotonic() - started)}s")
                upload_split(out, DB_KEY)
                out.unlink(missing_ok=True)
                after = base.DB_PATH.stat()
                if (after.st_size, after.st_mtime_ns) == (
                        before.st_size, before.st_mtime_ns):
                    _write_db_source_sidecar(before, sha)
                uploaded.append("goat_history.db")
        except Exception as e:
            log(f"FAIL db: {_safe_error(e)}")
            failed.append("db")
    try:
        objects = list_r2()
        total = sum(o["size"] for o in objects)
        log(f"R2 goat-backup objects={len(objects)} total_bytes={total} "
            f"free_tier_bytes={FREE_TIER_BYTES}")
        if total >= WARN_BYTES:
            log(f"WARN R2 goat-backup total {total} >= {WARN_BYTES}: "
                "retention decision needed, nothing pruned")
    except Exception as e:
        log(f"FAIL final R2 list: {_safe_error(e)}")
        failed.append("final-list")
    log(f"done uploaded={uploaded} failed={failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
