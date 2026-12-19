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

Encryption scope (B32): validate_backup_config checks the bucket and
prefix split with one scoped token per bucket, and the encryption
block. The key itself only ever arrives through the secure route
(Secure Vault); config and manifests carry a key id, never key
material. With GOAT_BACKUP_REQUIRE_ENCRYPTION=1 an upload refuses to
mint a token unless valid encryption metadata is supplied for the
already encrypted file, so plaintext cannot ship by accident once
the key step is done. --restore-check judges a manifest against the
object list only. It downloads nothing: a real download and extract
restore stays a separate, approved step.
  backup_to_r2.py --engine-snapshot --engine-repo <path> --engine-head <sha>

Engine snapshot is a one-off final snapshot, not part of the daily job.
Run it only after the completion bar is met: repo and live files
hash-identical, release SHA recorded, preflight passed. It refuses to
run unless the repo HEAD equals --engine-head and tracked files are
clean, and it records that exact SHA in the upload manifest.
"""
import argparse
import base64
import ctypes
import ctypes.util
import fcntl
import hashlib
import json
import os
import re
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
SETTLE_HOURS = 6
WAT = ZoneInfo("Africa/Lagos")


def log(m):
    line = f"{datetime.now(timezone.utc).isoformat()} {m}"
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


def cf(code):
    r = subprocess.run(
        ["/opt/hatch/bin/cloudflare", "execute",
         "--arguments-json", json.dumps({"code": code})],
        capture_output=True, text=True, timeout=300)
    if r.returncode:
        raise RuntimeError(r.stdout[-1000:] + r.stderr[-500:])
    return json.loads(json.loads(r.stdout)["content"][0]["text"])


def mint(keys):
    code = f'''async () => {{ const secret=[...crypto.getRandomValues(new Uint8Array(32))].map(b=>b.toString(16).padStart(2,"0")).join(""); await cloudflare.request({{method:"PUT",path:`/accounts/${{accountId}}/workers/scripts/goat-backup-upload/secrets`,body:{{name:"UPLOAD_SECRET",text:secret,type:"secret_text"}}}}); const exp=Math.floor(Date.now()/1000)+7200; const k=await crypto.subtle.importKey("raw",new TextEncoder().encode(secret),{{name:"HMAC",hash:"SHA-256"}},false,["sign"]); const out={{}}; for(const key of {json.dumps(keys)}){{const s=await crypto.subtle.sign("HMAC",k,new TextEncoder().encode(exp+":"+key)); out[key]=exp+"."+[...new Uint8Array(s)].map(b=>b.toString(16).padStart(2,"0")).join("")}} return out; }}'''
    return cf(code)


def upload(path, key, token):
    r = subprocess.run(
        ["curl", "-sS", "-m", "3600", "-X", "PUT",
         WORKER + "/upload?key=" + urllib.parse.quote(key),
         "-H", "x-upload-token: " + token,
         "-H", "content-type: application/octet-stream",
         "--data-binary", "@" + str(path)],
        capture_output=True, text=True, timeout=3700)
    if r.returncode:
        raise RuntimeError(r.stderr[-500:])
    try:
        return json.loads(r.stdout)
    except ValueError:
        raise RuntimeError("upload response: " + r.stdout[:500])


def list_r2():
    return cf('async () => { let out=[],cursor; do{const q={prefix:"goat-backup/"}; if(cursor)q.cursor=cursor; const r=await cloudflare.request({method:"GET",path:`/accounts/${accountId}/r2/buckets/goat-ai-bundles/objects`,query:q}); out.push(...r.result); cursor=r.result_info&&r.result_info.cursor;}while(cursor); return out; }')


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
    if "nonce" in enc:
        try:
            if len(base64.b64decode(str(enc["nonce"]), validate=True)) != 12:
                problems.append("encryption: nonce must be 12 bytes")
        except Exception:
            problems.append("encryption: nonce must be base64 12 bytes")
    leaked = sorted(_KEY_MATERIAL_FIELDS & set(enc))
    if leaked:
        problems.append(
            f"encryption: key material fields present {leaked}, "
            "keys never sit in config or manifests")
    return problems


# AES-256-GCM through libcrypto (OpenSSL EVP) via ctypes: the repo is
# stdlib only, so no new dependency. The key is injected by the caller
# at run time from the secure route; this module never reads, stores
# or logs key material. A fresh random 96 bit nonce is used per file.
# Associated data binds ciphertext to object key plus plaintext sha256,
# so a swapped object fails decryption loud. Ciphertext format is
# GCM ciphertext with the 16 byte tag appended.
_EVP_CTRL_GCM_SET_IVLEN = 0x9
_EVP_CTRL_GCM_GET_TAG = 0x10
_EVP_CTRL_GCM_SET_TAG = 0x11


def _libcrypto():
    name = ctypes.util.find_library("crypto") or "libcrypto.so.3"
    lib = ctypes.CDLL(name)
    lib.EVP_CIPHER_CTX_new.restype = ctypes.c_void_p
    lib.EVP_aes_256_gcm.restype = ctypes.c_void_p
    vp, ip = ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)
    for fn in (lib.EVP_EncryptInit_ex, lib.EVP_DecryptInit_ex):
        fn.argtypes = [vp, vp, vp, ctypes.c_char_p, ctypes.c_char_p]
    for fn in (lib.EVP_EncryptUpdate, lib.EVP_DecryptUpdate):
        fn.argtypes = [vp, ctypes.c_char_p, ip, ctypes.c_char_p,
                       ctypes.c_int]
    for fn in (lib.EVP_EncryptFinal_ex, lib.EVP_DecryptFinal_ex):
        fn.argtypes = [vp, ctypes.c_char_p, ip]
    lib.EVP_CIPHER_CTX_ctrl.argtypes = [vp, ctypes.c_int, ctypes.c_int,
                                        ctypes.c_char_p]
    lib.EVP_CIPHER_CTX_free.argtypes = [vp]
    return lib


def _check_key(key, key_id):
    if not isinstance(key, (bytes, bytearray)) or len(key) != 32:
        raise ValueError("backup encryption key must be 32 bytes")
    if not str(key_id or "").strip():
        raise ValueError("backup encryption key_id missing, refusing")


def _aad(object_key, plaintext_sha256):
    return f"{object_key}\n{plaintext_sha256}".encode()


def _gcm_crypt(encrypt, data_chunks, key, nonce, aad, tag=None):
    """Yield output chunks; final yielded item is the tag on encrypt.
    Raises ValueError on authentication failure."""
    lib = _libcrypto()
    ctx = lib.EVP_CIPHER_CTX_new()
    if not ctx:
        raise RuntimeError("libcrypto context failed")
    try:
        init = lib.EVP_EncryptInit_ex if encrypt else lib.EVP_DecryptInit_ex
        update = lib.EVP_EncryptUpdate if encrypt else lib.EVP_DecryptUpdate
        final = lib.EVP_EncryptFinal_ex if encrypt else lib.EVP_DecryptFinal_ex
        if init(ctx, lib.EVP_aes_256_gcm(), None, None, None) != 1:
            raise RuntimeError("gcm init failed")
        if lib.EVP_CIPHER_CTX_ctrl(ctx, _EVP_CTRL_GCM_SET_IVLEN, 12,
                                   None) != 1:
            raise RuntimeError("gcm iv length failed")
        if init(ctx, None, None, bytes(key), bytes(nonce)) != 1:
            raise RuntimeError("gcm key init failed")
        out_len = ctypes.c_int(0)
        if update(ctx, None, ctypes.byref(out_len), aad, len(aad)) != 1:
            raise RuntimeError("gcm aad failed")
        for chunk in data_chunks:
            buf = ctypes.create_string_buffer(len(chunk) + 16)
            if update(ctx, buf, ctypes.byref(out_len), chunk,
                      len(chunk)) != 1:
                raise RuntimeError("gcm update failed")
            yield buf.raw[:out_len.value]
        if not encrypt:
            if lib.EVP_CIPHER_CTX_ctrl(ctx, _EVP_CTRL_GCM_SET_TAG, 16,
                                       bytes(tag)) != 1:
                raise RuntimeError("gcm tag set failed")
        buf = ctypes.create_string_buffer(16)
        if final(ctx, buf, ctypes.byref(out_len)) != 1:
            raise ValueError("backup decryption failed authentication")
        if out_len.value:
            yield buf.raw[:out_len.value]
        if encrypt:
            tag_buf = ctypes.create_string_buffer(16)
            if lib.EVP_CIPHER_CTX_ctrl(ctx, _EVP_CTRL_GCM_GET_TAG, 16,
                                       tag_buf) != 1:
                raise RuntimeError("gcm tag get failed")
            yield tag_buf.raw
    finally:
        lib.EVP_CIPHER_CTX_free(ctx)


def encrypt_backup_bytes(data, key, key_id, object_key):
    _check_key(key, key_id)
    sha = hashlib.sha256(data).hexdigest()
    nonce = os.urandom(12)
    parts = list(_gcm_crypt(True, [data], key, nonce,
                            _aad(object_key, sha)))
    block = {"algorithm": "aes-256-gcm", "key_source": "secure-vault",
             "key_id": str(key_id),
             "nonce": base64.b64encode(nonce).decode(),
             "plaintext_sha256": sha}
    return b"".join(parts), block


def decrypt_backup_bytes(ciphertext, key, block, object_key):
    _check_key(key, (block or {}).get("key_id"))
    problems = encryption_problems(block)
    if problems:
        raise ValueError("; ".join(problems))
    if len(ciphertext) < 16:
        raise ValueError("ciphertext too short")
    nonce = base64.b64decode(block["nonce"], validate=True)
    plain = b"".join(_gcm_crypt(
        False, [ciphertext[:-16]], key, nonce,
        _aad(object_key, block.get("plaintext_sha256", "")),
        tag=ciphertext[-16:]))
    if hashlib.sha256(plain).hexdigest() != block.get("plaintext_sha256"):
        raise ValueError("plaintext sha256 mismatch after decrypt")
    return plain


def encrypt_backup_file(src, dst, key, key_id, object_key):
    _check_key(key, key_id)
    sha = base.sha256_file(src)
    nonce = os.urandom(12)
    def chunks():
        with open(src, "rb") as f:
            while True:
                data = f.read(1_000_000)
                if not data:
                    break
                yield data
    with open(dst, "wb") as out:
        for part in _gcm_crypt(True, chunks(), key, nonce,
                               _aad(object_key, sha)):
            out.write(part)
    return {"algorithm": "aes-256-gcm", "key_source": "secure-vault",
            "key_id": str(key_id),
            "nonce": base64.b64encode(nonce).decode(),
            "plaintext_sha256": sha}


def decrypt_backup_file(src, dst, key, block, object_key):
    """Synthetic and approved-restore use only. Callers must not run
    this on a real backup without the exact-yes approval."""
    _check_key(key, (block or {}).get("key_id"))
    problems = encryption_problems(block)
    if problems:
        raise ValueError("; ".join(problems))
    size = Path(src).stat().st_size
    if size < 16:
        raise ValueError("ciphertext too short")
    with open(src, "rb") as f:
        f.seek(size - 16)
        tag = f.read(16)
    def chunks():
        remaining = size - 16
        with open(src, "rb") as f:
            while remaining:
                data = f.read(min(1_000_000, remaining))
                if not data:
                    break
                remaining -= len(data)
                yield data
    nonce = base64.b64decode(block["nonce"], validate=True)
    tmp = Path(str(dst) + ".part")
    try:
        with open(tmp, "wb") as out:
            for part in _gcm_crypt(
                    False, chunks(), key, nonce,
                    _aad(object_key, block.get("plaintext_sha256", "")),
                    tag=tag):
                out.write(part)
        if base.sha256_file(tmp) != block.get("plaintext_sha256"):
            raise ValueError("plaintext sha256 mismatch after decrypt")
        tmp.replace(dst)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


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


def upload_split(path, key, extra=None, encryption=None,
                 encryption_key=None, encryption_key_id=None):
    if os.environ.get("GOAT_BACKUP_REQUIRE_ENCRYPTION") == "1" \
            and encryption_key is None:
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
    encrypted_tmp = None
    if encryption_key is not None:
        # Key injected by the caller from the secure route at run
        # time. Encrypt before any token is minted, so plaintext
        # never reaches the upload route.
        try:
            _check_key(encryption_key, encryption_key_id)
        except ValueError as e:
            raise RuntimeError(f"refusing upload, {e}")
        base.STAGING.mkdir(parents=True, exist_ok=True)
        encrypted_tmp = base.STAGING / (key.replace("/", "_") + ".enc")
        encryption = encrypt_backup_file(
            path, encrypted_tmp, encryption_key, encryption_key_id, key)
        path = encrypted_tmp
    elif os.environ.get("GOAT_BACKUP_REQUIRE_ENCRYPTION") == "1" \
            and encryption is None:
        raise RuntimeError(
            "refusing upload, encryption required but no key supplied "
            "through the secure route")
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
    tokens = mint(keys + [key + ".manifest.json"])
    results = []
    for (p, sz, psha), k in zip(parts, keys):
        r = upload(p, k, tokens[k])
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
                             ("algorithm", "key_source", "key_id",
                              "nonce", "plaintext_sha256")
                             if k in encryption}
    if extra:
        man.update(extra)
    mp = base.STAGING / (key.replace("/", "_") + ".manifest.json")
    mp.write_text(json.dumps(man, indent=2))
    r = upload(mp, key + ".manifest.json", tokens[key + ".manifest.json"])
    log(f"uploaded {key}.manifest.json etag={r['etag']}")
    man["manifest_size"] = mp.stat().st_size
    man["manifest_etag"] = _norm_etag(r["etag"])
    problems = verify_remote(man, list_r2())
    if problems:
        raise RuntimeError("R2 verify failed: " + "; ".join(problems))
    log(f"verified {key} parts={len(results)} size={size} sha256={sha}")
    with open(MANIFEST, "a") as f:
        f.write(json.dumps(man) + "\n")
    if encrypted_tmp is not None:
        encrypted_tmp.unlink(missing_ok=True)
    return man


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


def repo_bundle(repo, day):
    """Daily repo plus live-data bundle, uploaded to R2.

    Contents: git bundle of all refs (full history, restores any past
    commit), dirty tracked patch, untracked files minus secrets and
    junk, and small live pipeline state JSONs. Secrets never included:
    .env files, credentials, keys are excluded by _backup_excluded.
    """
    import tarfile
    repo = Path(repo)
    def git(*args):
        r = subprocess.run(["git", "-C", str(repo), *args],
                           capture_output=True, text=True, timeout=600)
        if r.returncode:
            raise RuntimeError(f"git {' '.join(args)}: {r.stderr[-500:]}")
        return r.stdout
    head = git("rev-parse", "HEAD").strip()
    key = repo_bundle_key(day, head)
    if key in manifest():
        log(f"skip repo bundle {key} in manifest")
        return None
    stage = base.STAGING / f"repo-bundle-{day}"
    stage.mkdir(parents=True, exist_ok=True)
    bundle = stage / "goat-engine.bundle"
    git("bundle", "create", str(bundle), "--all")
    (stage / "HEAD.txt").write_text(head + "\n")
    (stage / "dirty.patch").write_text(git("diff", "HEAD"))
    untracked = [p for p in git(
        "ls-files", "--others", "--exclude-standard").splitlines()
        if p and not _backup_excluded(p)]
    (stage / "untracked-list.txt").write_text("\n".join(untracked) + "\n")
    live = []
    for p in sorted(HIDDEN.glob("*.json")):
        if p.stat().st_size < 20_000_000 and not _backup_excluded(p.name):
            live.append(p)
    out = base.STAGING / f"repo-{day}-{head[:12]}.tar.xz"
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
        f"untracked={len(untracked)} live_state={len(live)}")
    man = upload_split(out, key, extra={
        "snapshot_kind": "repo-bundle-daily",
        "repo_head_sha": head,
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
    ap.add_argument("--require-encryption", action="store_true")
    ap.add_argument("--engine-snapshot", action="store_true")
    ap.add_argument("--engine-repo", default="")
    ap.add_argument("--engine-head", default="")
    ap.add_argument("--repo-bundle-only", action="store_true")
    ap.add_argument("--repo", default=str(
        Path.home() / "workspace" / "goat-engine"))
    a = ap.parse_args()
    base.STAGING.mkdir(parents=True, exist_ok=True)
    lock = open(HIDDEN / "backup_to_r2.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("lock held")
        return 0
    if a.verify_only:
        return verify_only()
    if a.restore_check:
        return restore_check(a.restore_check,
                             require_encryption=a.require_encryption)
    if a.engine_snapshot:
        if not a.engine_repo or not a.engine_head:
            log("FAIL engine snapshot: --engine-repo and --engine-head required")
            return 2
        try:
            man = engine_snapshot(a.engine_repo, a.engine_head)
        except Exception as e:
            log(f"FAIL engine snapshot: {e}")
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
            log(f"FAIL repo bundle: {e}")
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
        _total, latest = base.folder_fingerprint(base.RUNS_ROOT / day)
        if (time.time() - latest) / 3600 < SETTLE_HOURS:
            log(f"skip {day} not settled")
            continue
        try:
            out, sz, sha = base.compress_day(day, "1", False)
            log(f"compressed {day} {sz} sha256={sha}")
            upload_split(out, key)
            out.unlink(missing_ok=True)
            uploaded.append(day)
        except Exception as e:
            log(f"FAIL {day}: {e}")
            failed.append(day)
    if not a.skip_db:
        try:
            out, sz, sha = base.build_db_snapshot("1")
            log(f"db snapshot {sz} sha256={sha}")
            upload_split(out, "goat-backup/goat_history.db.xz")
            out.unlink(missing_ok=True)
            uploaded.append("goat_history.db")
        except Exception as e:
            log(f"FAIL db: {e}")
            failed.append("db")
    try:
        if repo_bundle(a.repo, today_wat.isoformat()):
            uploaded.append("repo-bundle")
    except Exception as e:
        log(f"FAIL repo bundle: {e}")
        failed.append("repo-bundle")
    try:
        objects = list_r2()
        total = sum(o["size"] for o in objects)
        log(f"R2 goat-backup objects={len(objects)} total_bytes={total} "
            f"free_tier_bytes={FREE_TIER_BYTES}")
        if total >= WARN_BYTES:
            log(f"WARN R2 goat-backup total {total} >= {WARN_BYTES}: "
                "retention decision needed, nothing pruned")
    except Exception as e:
        log(f"FAIL final R2 list: {e}")
        failed.append("final-list")
    log(f"done uploaded={uploaded} failed={failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
