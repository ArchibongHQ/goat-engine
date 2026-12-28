"""R2 backup: split manifest hashes and remote size/etag verification.

No network: mint, upload and list_r2 are faked. The live upload route
(worker plus Cloudflare connector) is proven by the r2_backup.log
evidence, not by this suite.
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(FILES)
sys.path.insert(0, FILES)

import backup_to_r2 as r2


def entry():
    return {
        "key": "goat-backup/goat_history.db.xz",
        "size": 120,
        "sha256": "whole",
        "parts": [
            {"key": "goat-backup/goat_history.db.xz.part000", "size": 50,
             "sha256": "a", "etag": "e0"},
            {"key": "goat-backup/goat_history.db.xz.part001", "size": 70,
             "sha256": "b", "etag": "e1"},
        ],
        "manifest_size": 10,
        "manifest_etag": "em",
    }


def objects():
    return [
        {"key": "goat-backup/goat_history.db.xz.part000", "size": 50,
         "etag": '"e0"'},
        {"key": "goat-backup/goat_history.db.xz.part001", "size": 70,
         "etag": "e1"},
        {"key": "goat-backup/goat_history.db.xz.manifest.json", "size": 10,
         "etag": "em"},
    ]


class VerifyRemote(unittest.TestCase):
    def test_matching_size_and_etag_verifies(self):
        self.assertEqual(r2.verify_remote(entry(), objects()), [])

    def test_missing_part_fails(self):
        problems = r2.verify_remote(entry(), objects()[:1])
        self.assertTrue(any("missing" in p for p in problems))

    def test_size_mismatch_fails(self):
        objs = objects()
        objs[0]["size"] = 49
        problems = r2.verify_remote(entry(), objs)
        self.assertTrue(any("size" in p for p in problems))

    def test_etag_mismatch_fails(self):
        objs = objects()
        objs[1]["etag"] = "other"
        problems = r2.verify_remote(entry(), objs)
        self.assertTrue(any("etag" in p for p in problems))

    def test_no_parts_recorded_fails(self):
        self.assertTrue(r2.verify_remote({"key": "k", "parts": []}, []))


class UploadSplit(unittest.TestCase):
    def test_split_parts_manifest_and_verify(self):
        data = bytes(range(256)) * 1  # 256 bytes, PART faked to 100
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            src = td / "blob.xz"
            src.write_bytes(data)
            uploaded = {}

            def fake_upload(path, key, token):
                blob = Path(path).read_bytes()
                uploaded[key] = blob
                return {"size": len(blob),
                        "etag": hashlib.md5(blob).hexdigest()}

            def fake_list():
                return [{"key": k, "size": len(v),
                         "etag": hashlib.md5(v).hexdigest()}
                        for k, v in uploaded.items()]

            manifest_path = td / "r2_backup_manifest.jsonl"
            with mock.patch.object(r2, "PART", 100), \
                    mock.patch.object(r2.base, "STAGING", td), \
                    mock.patch.object(r2, "MANIFEST", manifest_path), \
                    mock.patch.object(r2, "mint",
                                      lambda keys: {k: "t" for k in keys}), \
                    mock.patch.object(r2, "upload", fake_upload), \
                    mock.patch.object(r2, "list_r2", fake_list), \
                    mock.patch.object(r2, "log", lambda m: None):
                man = r2.upload_split(src, "goat-backup/blob.xz")

            self.assertEqual([p["size"] for p in man["parts"]],
                             [100, 100, 56])
            self.assertEqual(man["size"], 256)
            self.assertEqual(man["sha256"],
                             hashlib.sha256(data).hexdigest())
            joined = b"".join(
                uploaded[f"goat-backup/blob.xz.part{i:03d}"]
                for i in range(3))
            self.assertEqual(joined, data)
            for i, part in enumerate(man["parts"]):
                chunk = data[i * 100:(i + 1) * 100]
                self.assertEqual(part["sha256"],
                                 hashlib.sha256(chunk).hexdigest())
            self.assertIn("goat-backup/blob.xz.manifest.json", uploaded)
            recorded = json.loads(manifest_path.read_text().strip())
            self.assertEqual(recorded["key"], "goat-backup/blob.xz")
            self.assertEqual(recorded["manifest_etag"],
                             man["manifest_etag"])

    def test_small_file_uploads_unsplit(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            src = td / "small.tar.xz"
            src.write_bytes(b"hello")
            uploaded = {}

            def fake_upload(path, key, token):
                blob = Path(path).read_bytes()
                uploaded[key] = blob
                return {"size": len(blob),
                        "etag": hashlib.md5(blob).hexdigest()}

            def fake_list():
                return [{"key": k, "size": len(v),
                         "etag": hashlib.md5(v).hexdigest()}
                        for k, v in uploaded.items()]

            with mock.patch.object(r2.base, "STAGING", td), \
                    mock.patch.object(r2, "MANIFEST",
                                      td / "r2_backup_manifest.jsonl"), \
                    mock.patch.object(r2, "mint",
                                      lambda keys: {k: "t" for k in keys}), \
                    mock.patch.object(r2, "upload", fake_upload), \
                    mock.patch.object(r2, "list_r2", fake_list), \
                    mock.patch.object(r2, "log", lambda m: None):
                man = r2.upload_split(src, "goat-backup/runs/x.tar.xz")
            self.assertEqual([p["key"] for p in man["parts"]],
                             ["goat-backup/runs/x.tar.xz"])


class EngineSnapshot(unittest.TestCase):
    def test_refuses_head_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            os.system(f"cd {td} && git init -q && git config user.email t@t && "
                      "git config user.name t && echo x > f && git add f && "
                      "git commit -qm init")
            with self.assertRaises(RuntimeError):
                r2.engine_snapshot(td, "0" * 40)

    def test_snapshot_records_head_sha_in_manifest(self):
        import subprocess
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            repo = td / "repo"; repo.mkdir()
            def git(*a):
                return subprocess.run(["git", "-C", str(repo), *a],
                                      capture_output=True, text=True,
                                      check=True).stdout.strip()
            git("init", "-q"); git("config", "user.email", "t@t")
            git("config", "user.name", "t")
            (repo / "engine.py").write_text("x = 1\n")
            git("add", "engine.py"); git("commit", "-qm", "init")
            head = git("rev-parse", "HEAD")
            uploaded = {}
            def fake_upload(path, key, token):
                blob = Path(path).read_bytes(); uploaded[key] = blob
                return {"size": len(blob),
                        "etag": hashlib.md5(blob).hexdigest()}
            def fake_list():
                return [{"key": k, "size": len(v),
                         "etag": hashlib.md5(v).hexdigest()}
                        for k, v in uploaded.items()]
            with mock.patch.object(r2.base, "STAGING", td), \
                    mock.patch.object(r2, "MANIFEST",
                                      td / "r2_backup_manifest.jsonl"), \
                    mock.patch.object(r2, "mint",
                                      lambda keys: {k: "t" for k in keys}), \
                    mock.patch.object(r2, "upload", fake_upload), \
                    mock.patch.object(r2, "list_r2", fake_list), \
                    mock.patch.object(r2, "log", lambda m: None):
                man = r2.engine_snapshot(str(repo), head)
            self.assertEqual(man["repo_head_sha"], head)
            self.assertEqual(man["snapshot_kind"], "engine-final")
            self.assertTrue(man["key"].startswith("goat-backup/engine/"))
            self.assertIn(head[:12], man["key"])


class RepoBundle(unittest.TestCase):
    def test_secret_and_junk_paths_excluded(self):
        for p in [".env", "files/.env.local", "x/credentials.json",
                  "id_rsa", "a.pem", "worktrees/w/f.py", "~/f",
                  "node_modules/x.js"]:
            self.assertTrue(r2._backup_excluded(p), p)
        for p in ["files/engine.py", "notes.md", "data/ledger.json"]:
            self.assertFalse(r2._backup_excluded(p), p)

    def test_bundle_key_dated_with_head(self):
        key = r2.repo_bundle_key("2026-12-17", "08dfd2e1234567")
        self.assertEqual(
            key, "goat-backup/repo/2026-12-17-08dfd2e12345.tar.xz")


class Policy(unittest.TestCase):
    def test_warn_below_free_tier(self):
        self.assertLess(r2.WARN_BYTES, r2.FREE_TIER_BYTES)
        self.assertEqual(r2.WARN_BYTES, 8_000_000_000)

    def test_no_dropbox_upload_route(self):
        src = Path(FILES, "backup_to_r2.py").read_text()
        self.assertNotIn("dropbox create-file", src)
        self.assertNotIn("REMOTE_ROOT", src)

    def test_r2_cron_mirror_and_dropbox_disabled(self):
        cron = Path(ROOT, "crons", "daily",
                    "goat-r2-backup__daily@11:00:00.md").read_text()
        self.assertIn("id: goat-r2-backup", cron)
        self.assertIn("backup_to_r2.py", cron)
        self.assertIn("Africa/Lagos", cron)
        dropbox = Path(ROOT, "crons", "daily",
                       "goat-dropbox-backup__daily@11:00:00.md").read_text()
        self.assertIn("enabled: false", dropbox)


def good_config():
    return {
        "buckets": {
            "backups": {"bucket": "goat-backups", "prefix": "goat-backup/",
                        "token": {"bucket": "goat-backups",
                                  "permissions": ["put", "get"],
                                  "ttl_seconds": 3600,
                                  "presign_get_seconds": 900}},
            "bundles": {"bucket": "goat-bundles", "prefix": "bundles/",
                        "token": {"bucket": "goat-bundles",
                                  "permissions": ["put"],
                                  "ttl_seconds": 3600,
                                  "presign_get_seconds": 900}},
            "uploads": {"bucket": "goat-uploads", "prefix": "uploads/",
                        "token": {"bucket": "goat-uploads",
                                  "permissions": ["put"],
                                  "ttl_seconds": 3600,
                                  "presign_get_seconds": 900}},
        },
        "encryption": {"algorithm": "aes-256-gcm",
                       "key_source": "secure-vault",
                       "key_id": "backup-key-2026"},
    }


def good_entry():
    e = entry()
    e["sha256"] = "a" * 64
    e["parts"][0]["sha256"] = "b" * 64
    e["parts"][1]["sha256"] = "c" * 64
    e["encryption"] = {"algorithm": "aes-256-gcm",
                       "key_source": "secure-vault",
                       "key_id": "backup-key-2026"}
    return e


class BackupEncryptionScope(unittest.TestCase):
    def test_good_split_config_passes(self):
        self.assertEqual(r2.validate_backup_config(good_config()), [])

    def test_one_bucket_for_all_fails(self):
        c = good_config()
        for v in c["buckets"].values():
            v["bucket"] = "goat-ai-bundles"
            v["token"]["bucket"] = "goat-ai-bundles"
        self.assertTrue(any("distinct" in p
                            for p in r2.validate_backup_config(c)))

    def test_overlapping_prefix_and_wildcard_fail(self):
        c = good_config()
        c["buckets"]["bundles"]["prefix"] = "goat-backup/bundles/"
        self.assertTrue(r2.validate_backup_config(c))
        c = good_config()
        c["buckets"]["uploads"]["prefix"] = "*"
        self.assertTrue(r2.validate_backup_config(c))

    def test_token_scope_mismatch_delete_and_long_life_fail(self):
        for mutate in (
                lambda t: t.update(bucket="other"),
                lambda t: t.update(permissions=["put", "delete"]),
                lambda t: t.update(permissions=["admin"]),
                lambda t: t.update(ttl_seconds=86400),
                lambda t: t.update(presign_get_seconds=3600)):
            c = good_config()
            mutate(c["buckets"]["backups"]["token"])
            self.assertTrue(r2.validate_backup_config(c), c)

    def test_encryption_key_only_via_secure_route(self):
        self.assertEqual(r2.encryption_problems(good_config()["encryption"]), [])
        for bad in (None, {}, {"algorithm": "aes-256-gcm",
                               "key_source": "env", "key_id": "k"},
                    {"algorithm": "aes-256-gcm",
                     "key_source": "secure-vault"},
                    {"algorithm": "aes-128-gcm",
                     "key_source": "secure-vault", "key_id": "k"},
                    {"algorithm": "aes-256-gcm",
                     "key_source": "secure-vault", "key_id": "k",
                     "key": "material-must-never-sit-in-config"}):
            self.assertTrue(r2.encryption_problems(bad), bad)

    def test_upload_refuses_when_encryption_required_but_unproven(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "x.tar.xz"; src.write_bytes(b"plain")
            with mock.patch.dict(os.environ,
                                 {"GOAT_BACKUP_REQUIRE_ENCRYPTION": "1"}), \
                    mock.patch.object(r2, "mint") as mint:
                with self.assertRaises(RuntimeError):
                    r2.upload_split(src, "goat-backup/runs/x.tar.xz")
                mint.assert_not_called()

    def test_restore_manifest_check_without_download(self):
        self.assertEqual(
            r2.restore_manifest_problems(good_entry(), objects(),
                                         require_encryption=True), [])

    def test_restore_manifest_check_catches_bad_shape(self):
        e = good_entry(); e["size"] = 999
        self.assertTrue(any("size" in p for p in
                            r2.restore_manifest_problems(e, objects())))
        e = good_entry(); e["parts"] = list(reversed(e["parts"]))
        self.assertTrue(r2.restore_manifest_problems(e, objects()))
        e = good_entry(); del e["encryption"]
        self.assertTrue(r2.restore_manifest_problems(
            e, objects(), require_encryption=True))
        e = good_entry(); e["key"] = "elsewhere/x.tar.xz"
        self.assertTrue(r2.restore_manifest_problems(e, objects()))
        e = good_entry(); e["sha256"] = "short"
        self.assertTrue(r2.restore_manifest_problems(e, objects()))


import subprocess as _sp
import time as _time
from contextlib import contextmanager


@contextmanager
def patched_paths(td):
    """Patch LOG and MANIFEST both, so no test writes live state."""
    td = Path(td)
    with mock.patch.object(r2, "LOG", td / "r2_backup.log"), \
            mock.patch.object(r2, "MANIFEST",
                              td / "r2_backup_manifest.jsonl"), \
            mock.patch.object(r2, "HIDDEN", td), \
            mock.patch.object(r2, "CF_BACKOFF", (0, 0)):
        yield td


def cf_ok(payload):
    inner = json.dumps(payload)
    outer = json.dumps({"content": [{"text": inner}]})
    return _sp.CompletedProcess([], 0, stdout=outer, stderr="")


class CfRetry(unittest.TestCase):
    def run_cf(self, fake_run, td, label="mint"):
        with patched_paths(td), \
                mock.patch.object(r2.subprocess, "run", fake_run):
            return r2.cf("async () => { SECRET-CODE-TEXT }", label)

    def test_timeout_once_then_success(self):
        calls = []

        def fake(cmd, **kw):
            calls.append(kw.get("timeout"))
            if len(calls) == 1:
                raise _sp.TimeoutExpired(cmd, kw.get("timeout"))
            return cf_ok({"k": "tok"})

        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(self.run_cf(fake, td), {"k": "tok"})
            log_text = (Path(td) / "r2_backup.log").read_text()
        self.assertEqual(calls, [180, 180])
        self.assertIn("mint", log_text)
        self.assertNotIn("SECRET-CODE-TEXT", log_text)

    def test_timeouts_exhausted_bounded_and_redacted(self):
        calls = []

        def fake(cmd, **kw):
            calls.append(1)
            raise _sp.TimeoutExpired(cmd, kw.get("timeout"))

        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(RuntimeError) as cm:
                self.run_cf(fake, td)
            log_text = (Path(td) / "r2_backup.log").read_text()
        self.assertEqual(len(calls), 3)
        self.assertNotIn("SECRET-CODE-TEXT", str(cm.exception))
        self.assertNotIn("SECRET-CODE-TEXT", log_text)

    def test_equivalent_write_then_success_no_stdout_in_log(self):
        calls = []

        def fake(cmd, **kw):
            calls.append(1)
            if len(calls) == 1:
                return _sp.CompletedProcess(
                    [], 1,
                    stdout="equivalent connector write already running "
                           "tok=123.deadbeefdeadbeefdeadbeefdeadbeef",
                    stderr="")
            return cf_ok({"k": "tok"})

        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(self.run_cf(fake, td), {"k": "tok"})
            log_text = (Path(td) / "r2_backup.log").read_text()
        self.assertEqual(len(calls), 2)
        self.assertNotIn("deadbeef", log_text)

    def test_list_timeout_then_connector_error_then_success(self):
        # Live 20 Dec 2026: list timed out at 60s, the retry failed
        # in 1s with a plain connector error, and the day was marked
        # failed after its parts and manifest had uploaded. List is
        # a read, so that error gets the third bounded try.
        calls = []

        def fake(cmd, **kw):
            calls.append(1)
            if len(calls) == 1:
                raise _sp.TimeoutExpired(cmd, kw.get("timeout"))
            if len(calls) == 2:
                return _sp.CompletedProcess(
                    [], 1, stdout="connector busy", stderr="")
            return cf_ok([{"key": "goat-backup/runs/x.tar.xz"}])

        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(
                self.run_cf(fake, td, label="list"),
                [{"key": "goat-backup/runs/x.tar.xz"}])
            log_text = (Path(td) / "r2_backup.log").read_text()
        self.assertEqual(len(calls), 3)
        self.assertNotIn("SECRET-CODE-TEXT", log_text)

    def test_list_connector_errors_exhausted_bounded(self):
        calls = []

        def fake(cmd, **kw):
            calls.append(1)
            return _sp.CompletedProcess(
                [], 1, stdout="connector busy", stderr="")

        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(RuntimeError):
                self.run_cf(fake, td, label="list")
        self.assertEqual(len(calls), 3)

    def test_list_and_mint_use_long_timeout(self):
        # List and mint calls took 8 to 16s live, then passed 60s
        # on 20 Dec 2026. Both get the longer bound.
        calls = []

        def fake(cmd, **kw):
            calls.append(kw.get("timeout"))
            return cf_ok([])

        with tempfile.TemporaryDirectory() as td:
            self.run_cf(fake, td, label="list")
            self.run_cf(fake, td, label="mint")
        self.assertEqual(calls, [r2.CF_TIMEOUT, r2.CF_TIMEOUT])
        self.assertEqual(r2.CF_TIMEOUT, 180)
        self.assertEqual(r2.CF_BACKOFF, (45, 90))

    def test_each_try_code_differs_for_connector_dedupe(self):
        # Connector rejects an identical execute while a timed-out
        # one is pending, live 20 Dec 2026. Each try must differ.
        codes = []

        def fake(cmd, **kw):
            codes.append(cmd[-1])
            if len(codes) < 3:
                return _sp.CompletedProcess(
                    [], 3, stdout="identical connector write "
                                   "has not finished", stderr="")
            return cf_ok({"k": "tok"})

        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(self.run_cf(fake, td), {"k": "tok"})
            log_text = (Path(td) / "r2_backup.log").read_text()
        self.assertEqual(len(set(codes)), 3)
        self.assertNotIn("SECRET-CODE-TEXT", log_text)

    def test_list_requests_large_page(self):
        # Default R2 list page is 20 objects; at 88 objects the
        # cursor loop passed the 60s connector bound live on
        # 20 Dec 2026. One 1000 page returned all 88 in ~10s.
        seen = {}

        def fake_cf(code, label):
            seen["code"] = code
            seen["label"] = label
            return []

        with mock.patch.object(r2, "cf", fake_cf):
            self.assertEqual(r2.list_r2(), [])
        self.assertEqual(seen["label"], "list")
        self.assertIn("per_page:1000", seen["code"])
        # Only the three fields verification reads come back, so
        # the reply stays small. An approved rerun on 20 Dec 2026
        # failed preflight three times when full object records
        # returned list items missing required fields.
        self.assertIn("{key:o.key,size:o.size,etag:o.etag}",
                      seen["code"])

    def test_list_bad_shape_logs_field_counts_not_payload(self):
        # A bad shape log line names field names and counts only,
        # so the failure is diagnosable without a diagnostic call
        # and without any payload value reaching the log.
        replies = [[{"key": "secret-key-value", "size": 5},
                    {"name": "secret-name-value"}],
                   [{"key": "goat-backup/runs/x.tar.xz",
                     "size": 5, "etag": "e0"}]]

        def fake_cf(code, label):
            return replies.pop(0)

        with tempfile.TemporaryDirectory() as td:
            with patched_paths(td), \
                    mock.patch.object(r2, "cf", fake_cf), \
                    mock.patch.object(r2.time, "sleep",
                                      lambda s: None):
                out = r2.list_r2()
            log_text = (Path(td) / "r2_backup.log").read_text()
        self.assertEqual(len(out), 1)
        self.assertIn("items:2", log_text)
        self.assertIn("missing[etag:2,key:1,size:1]", log_text)
        self.assertNotIn("secret-key-value", log_text)
        self.assertNotIn("secret-name-value", log_text)

    def test_list_bad_shape_then_success(self):
        # Live 20 Dec 2026: a verify list returned a non-list
        # payload with a zero return code and verify_remote
        # crashed with a type error after upload. Bad shape is
        # retried bounded, payload never logged.
        replies = [{"pending": "secret-payload"},
                   [{"key": "goat-backup/runs/x.tar.xz",
                     "size": 5, "etag": "e0"}]]

        def fake_cf(code, label):
            return replies.pop(0)

        with tempfile.TemporaryDirectory() as td:
            with patched_paths(td), \
                    mock.patch.object(r2, "cf", fake_cf), \
                    mock.patch.object(r2.time, "sleep",
                                      lambda s: None):
                out = r2.list_r2()
            log_text = (Path(td) / "r2_backup.log").read_text()
        self.assertEqual(len(out), 1)
        self.assertIn("error=BadShape type=dict", log_text)
        self.assertNotIn("secret-payload", log_text)

    def test_list_bad_shape_exhausted_bounded(self):
        calls = []

        def fake_cf(code, label):
            calls.append(1)
            return "not-a-list"

        with tempfile.TemporaryDirectory() as td:
            with patched_paths(td), \
                    mock.patch.object(r2, "cf", fake_cf), \
                    mock.patch.object(r2.time, "sleep",
                                      lambda s: None):
                with self.assertRaises(RuntimeError):
                    r2.list_r2()
        self.assertEqual(len(calls), 3)

    def test_other_error_retried_bounded_and_redacted(self):
        calls = []

        def fake(cmd, **kw):
            calls.append(1)
            return _sp.CompletedProcess(
                [], 1, stdout="boom tok=123.abcdefabcdefabcdefabcdef",
                stderr="SECRET-CODE-TEXT")

        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(RuntimeError) as cm:
                self.run_cf(fake, td)
        self.assertEqual(len(calls), 3)
        self.assertNotIn("abcdef", str(cm.exception))
        self.assertNotIn("SECRET-CODE-TEXT", str(cm.exception))


class SignatureRemint(unittest.TestCase):
    def test_signature_failure_remints_once_and_retries(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            src = td / "x.tar.xz"; src.write_bytes(b"hello")
            mints, uploads = [], []

            def fake_mint(keys):
                mints.append(list(keys))
                return {k: f"tok{len(mints)}" for k in keys}

            def fake_upload(path, key, token):
                uploads.append((key, token))
                if token == "tok1" and key.endswith("x.tar.xz"):
                    raise RuntimeError("upload rejected: signature")
                blob = Path(path).read_bytes()
                return {"size": len(blob),
                        "etag": hashlib.md5(blob).hexdigest()}

            def fake_list():
                seen = {}
                for key, _tok in uploads:
                    seen[key] = True
                out = []
                for key in seen:
                    if key.endswith(".manifest.json"):
                        blob = (td / "goat-backup_runs_x.tar.xz"
                                ".manifest.json").read_bytes()
                    else:
                        blob = b"hello"
                    out.append({"key": key, "size": len(blob),
                                "etag": hashlib.md5(blob).hexdigest()})
                return out

            with patched_paths(td), \
                    mock.patch.object(r2.base, "STAGING", td), \
                    mock.patch.object(r2, "mint", fake_mint), \
                    mock.patch.object(r2, "upload", fake_upload), \
                    mock.patch.object(r2, "list_r2", fake_list):
                man = r2.upload_split(src, "goat-backup/runs/x.tar.xz")
            self.assertEqual(man["size"], 5)
            self.assertEqual(len(mints), 2)
            log_text = (td / "r2_backup.log").read_text()
            self.assertNotIn("tok1", log_text)
            self.assertNotIn("tok2", log_text)

    def test_second_signature_failure_is_final(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            src = td / "x.tar.xz"; src.write_bytes(b"hello")
            mints = []

            def fake_mint(keys):
                mints.append(1)
                return {k: "t" for k in keys}

            def fake_upload(path, key, token):
                raise RuntimeError("upload rejected: signature")

            with patched_paths(td), \
                    mock.patch.object(r2.base, "STAGING", td), \
                    mock.patch.object(r2, "mint", fake_mint), \
                    mock.patch.object(r2, "upload", fake_upload), \
                    mock.patch.object(r2, "list_r2", lambda: []):
                with self.assertRaises(RuntimeError):
                    r2.upload_split(src, "goat-backup/runs/x.tar.xz")
            self.assertEqual(len(mints), 2)


class StagedReuse(unittest.TestCase):
    def test_reuse_on_hash_and_fingerprint_match(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            staged = td / "2026-12-16.tar.xz"
            staged.write_bytes(b"archive")
            sha = hashlib.sha256(b"archive").hexdigest()
            (td / "2026-12-16.tar.xz.sha256.json").write_text(json.dumps(
                {"sha256": sha, "size": 7, "total": 10, "latest": 100.0}))
            with patched_paths(td), \
                    mock.patch.object(r2.base, "STAGING", td), \
                    mock.patch.object(r2.base, "compress_day") as comp:
                out, sz, got = r2.compress_day_reuse(
                    "2026-12-16", 10, 100.0)
            comp.assert_not_called()
            self.assertEqual((out, sz, got), (staged, 7, sha))

    def test_hash_mismatch_recompresses_and_records_sidecar(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            staged = td / "2026-12-16.tar.xz"
            staged.write_bytes(b"tampered")
            (td / "2026-12-16.tar.xz.sha256.json").write_text(json.dumps(
                {"sha256": "0" * 64, "size": 8, "total": 10,
                 "latest": 100.0}))

            def fake_compress(day, level, dry):
                staged.write_bytes(b"fresh")
                return staged, 5, hashlib.sha256(b"fresh").hexdigest()

            with patched_paths(td), \
                    mock.patch.object(r2.base, "STAGING", td), \
                    mock.patch.object(r2.base, "compress_day",
                                      fake_compress):
                out, sz, sha = r2.compress_day_reuse(
                    "2026-12-16", 10, 100.0)
            side = json.loads(
                (td / "2026-12-16.tar.xz.sha256.json").read_text())
            self.assertEqual(side["sha256"], sha)
            self.assertEqual(side["total"], 10)


class DbSnapshotSkip(unittest.TestCase):
    """An unchanged history DB must not be vacuumed and recompressed
    every run: on 25 Dec 2026 that silent stage outlived the worker
    limit and killed the run before the repo bundle and final list."""

    def run_skip(self, td, entry_ts, mtime, sidecar=None, force=False):
        td = Path(td)
        db = td / "goat_history.db"
        db.write_bytes(b"history")
        os.utime(db, (mtime, mtime))
        if sidecar is not None:
            (td / "db_snapshot_source.json").write_text(
                json.dumps(sidecar))
        man = {}
        if entry_ts is not None:
            man = {"goat-backup/goat_history.db.xz": {
                "key": "goat-backup/goat_history.db.xz",
                "sha256": "s" * 64, "ts": entry_ts}}
        with patched_paths(td), \
                mock.patch.object(r2.base, "DB_PATH", db):
            return r2.db_snapshot_skip(man, force=force), db

    def test_source_older_than_verified_upload_skips_and_seeds(self):
        with tempfile.TemporaryDirectory() as td:
            skip, db = self.run_skip(
                td, "2026-12-23T10:55:05+00:00", 1766000000)
            self.assertTrue(skip)
            side = json.loads(
                (Path(td) / "db_snapshot_source.json").read_text())
            self.assertEqual(side["snapshot_sha256"], "s" * 64)
            self.assertEqual(side["source_size"], db.stat().st_size)
            self.assertEqual(
                side["source_sha256"],
                hashlib.sha256(b"history").hexdigest())

    def test_source_newer_than_upload_rebuilds(self):
        with tempfile.TemporaryDirectory() as td:
            skip, _ = self.run_skip(
                td, "2026-12-23T10:55:05+00:00", 1799000000)
            self.assertFalse(skip)

    def test_sidecar_fingerprint_match_skips(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            db = td / "goat_history.db"
            db.write_bytes(b"history")
            st = db.stat()
            sidecar = {
                "source_size": st.st_size,
                "source_mtime_ns": st.st_mtime_ns,
                "source_sha256": hashlib.sha256(b"history").hexdigest(),
                "snapshot_sha256": "s" * 64}
            skip, _ = self.run_skip(
                td, "2020-01-01T00:00:00+00:00", st.st_mtime,
                sidecar=sidecar)
            self.assertTrue(skip)

    def test_sidecar_snapshot_mismatch_rebuilds_when_newer(self):
        with tempfile.TemporaryDirectory() as td:
            sidecar = {"source_size": 7, "source_mtime_ns": 1,
                       "source_sha256": "x" * 64,
                       "snapshot_sha256": "y" * 64}
            skip, _ = self.run_skip(
                td, "2026-12-23T10:55:05+00:00", 1799000000,
                sidecar=sidecar)
            self.assertFalse(skip)

    def test_force_and_missing_entry_rebuild(self):
        with tempfile.TemporaryDirectory() as td:
            skip, _ = self.run_skip(
                td, "2026-12-23T10:55:05+00:00", 1766000000,
                force=True)
            self.assertFalse(skip)
        with tempfile.TemporaryDirectory() as td:
            skip, _ = self.run_skip(td, None, 1766000000)
            self.assertFalse(skip)


class LfsDiffExcludes(unittest.TestCase):
    def test_lfs_patterns_excluded_from_dirty_diff(self):
        # 25 Dec 2026: git diff HEAD died on the 176MB LFS corpus
        # file because git-lfs is not installed, failing the whole
        # repo bundle. LFS paths are excluded from the dirty patch
        # and named in it instead.
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            (repo / ".gitattributes").write_text(
                "# comment\n"
                "files/golden_master/corpus/inputs/events.json "
                "filter=lfs diff=lfs merge=lfs -text\n"
                "*.bin filter=lfs diff=lfs merge=lfs -text\n"
                "*.md text\n")
            self.assertEqual(
                r2._lfs_diff_excludes(repo),
                [":(exclude)files/golden_master/corpus/inputs/"
                 "events.json", ":(exclude,glob)*.bin"])

    def test_no_gitattributes_no_excludes(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(r2._lfs_diff_excludes(Path(td)), [])


class PreflightAndLock(unittest.TestCase):
    def main_patches(self, td, order, list_side=None):
        td = Path(td)
        runs = td / "runs"; (runs / "2026-12-16").mkdir(parents=True)

        def fake_list():
            order.append("list")
            if list_side:
                raise list_side
            return []

        def fake_compress(day, total, latest):
            order.append("compress")
            out = td / f"{day}.tar.xz"; out.write_bytes(b"x")
            return out, 1, "a" * 64

        return [
            mock.patch.object(sys, "argv", ["backup_to_r2.py", "--skip-db"]),
            mock.patch.object(r2.base, "RUNS_ROOT", runs),
            mock.patch.object(r2.base, "STAGING", td),
            mock.patch.object(r2.base, "folder_fingerprint",
                              lambda p: (10, _time.time() - 90000)),
            mock.patch.object(r2, "list_r2", fake_list),
            mock.patch.object(r2, "compress_day_reuse", fake_compress),
            mock.patch.object(r2, "upload_split",
                              lambda out, key: order.append("upload")),
            mock.patch.object(r2, "repo_bundle", lambda repo, day: None),
            # Lane 4491: a successful run now uploads the manifest
            # index last. Faked at the same worker boundary as
            # upload_split above; the real index upload has its
            # own ManifestIndex tests.
            mock.patch.object(
                r2, "upload_manifest_index",
                lambda day=None: order.append("index")),
        ]

    def test_preflight_list_runs_before_compression(self):
        with tempfile.TemporaryDirectory() as td:
            order = []
            with patched_paths(td):
                for p in self.main_patches(td, order):
                    p.start()
                try:
                    rc = r2.main()
                finally:
                    mock.patch.stopall()
            self.assertEqual(rc, 0)
            self.assertLess(order.index("list"), order.index("compress"))
            self.assertLess(order.index("upload"), order.index("index"))

    def test_preflight_failure_fails_before_compression(self):
        with tempfile.TemporaryDirectory() as td:
            order = []
            with patched_paths(td):
                for p in self.main_patches(
                        td, order,
                        list_side=RuntimeError("cloudflare list failed")):
                    p.start()
                try:
                    rc = r2.main()
                finally:
                    mock.patch.stopall()
            self.assertEqual(rc, 1)
            self.assertNotIn("compress", order)

    def test_lock_held_exits_nonzero(self):
        import fcntl
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            holder = open(td / "backup_to_r2.lock", "w")
            holder.write("pid=999 started=test")
            holder.flush()
            fcntl.flock(holder, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                with patched_paths(td), \
                        mock.patch.object(sys, "argv",
                                          ["backup_to_r2.py", "--skip-db"]), \
                        mock.patch.object(r2.base, "STAGING", td):
                    rc = r2.main()
                log_text = (td / "r2_backup.log").read_text()
            finally:
                holder.close()
            self.assertNotEqual(rc, 0)
            self.assertIn("lock held", log_text)


class UploadRetry(unittest.TestCase):
    # Live 20 Dec 2026: the 19 Dec archive failed with "upload
    # response: not json", no HTTP status recorded, no retry, so
    # one transient worker reply killed the whole day.
    def run_upload(self, fake, td):
        with patched_paths(td), \
                mock.patch.object(r2.subprocess, "run", fake), \
                mock.patch.object(r2.time, "sleep", lambda s: None):
            return r2.upload(Path(td) / "p.part000",
                             "goat-backup/runs/x.tar.xz.part000",
                             "tok-secret-value")

    def test_not_json_then_success_logs_status_not_body(self):
        calls = []

        def fake(cmd, **kw):
            calls.append(cmd)
            if len(calls) == 1:
                return _sp.CompletedProcess(
                    [], 0, stdout="<html>busy</html>\n503", stderr="")
            return _sp.CompletedProcess(
                [], 0,
                stdout='{"size": 5, "etag": "e0"}\n200', stderr="")

        with tempfile.TemporaryDirectory() as td:
            body = self.run_upload(fake, td)
            log_text = (Path(td) / "r2_backup.log").read_text()
        self.assertEqual(body, {"size": 5, "etag": "e0"})
        self.assertEqual(len(calls), 2)
        self.assertIn("attempt=1 not_json http=503", log_text)
        self.assertNotIn("busy", log_text)
        self.assertNotIn("tok-secret-value", log_text)

    def test_not_json_exhausted_bounded(self):
        calls = []

        def fake(cmd, **kw):
            calls.append(1)
            return _sp.CompletedProcess(
                [], 0, stdout="gateway page\n502", stderr="")

        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(RuntimeError) as cm:
                self.run_upload(fake, td)
        self.assertEqual(len(calls), 3)
        self.assertIn("not_json http=502", str(cm.exception))
        self.assertNotIn("gateway", str(cm.exception))

    def test_signature_raises_at_once_for_remint(self):
        calls = []

        def fake(cmd, **kw):
            calls.append(1)
            return _sp.CompletedProcess(
                [], 0,
                stdout='{"error": "bad signature"}\n403', stderr="")

        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(RuntimeError) as cm:
                self.run_upload(fake, td)
        self.assertEqual(len(calls), 1)
        self.assertIn("signature", str(cm.exception))


class RestoreDownload(unittest.TestCase):
    def test_download_joins_parts_verifies_and_extracts(self):
        import io, tarfile
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:xz") as tf:
            data = b"hello restore\n"
            info = tarfile.TarInfo("inner.txt"); info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
        blob = buf.getvalue()
        half = len(blob) // 2
        chunks = {"goat-backup/runs/x.tar.xz.part000": blob[:half],
                  "goat-backup/runs/x.tar.xz.part001": blob[half:]}
        entry = {"key": "goat-backup/runs/x.tar.xz", "size": len(blob),
                 "sha256": hashlib.sha256(blob).hexdigest(),
                 "parts": [{"key": k, "size": len(v),
                            "sha256": hashlib.sha256(v).hexdigest(),
                            "etag": "e"} for k, v in chunks.items()]}
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            def fake_download(key, token, dest):
                Path(dest).write_bytes(chunks[key])
            with mock.patch.object(r2, "manifest",
                                   return_value={entry["key"]: entry}), \
                    mock.patch.object(r2, "list_r2", return_value=[
                        {"key": p["key"], "size": p["size"], "etag": "e"}
                        for p in entry["parts"]]), \
                    mock.patch.object(r2, "mint",
                                      return_value={k: "t" for k in chunks}), \
                    mock.patch.object(r2, "download_part", fake_download), \
                    mock.patch.object(r2, "LOG", td / "log"):
                rc = r2.restore_download(entry["key"], td / "out")
            self.assertEqual(rc, 0)
            self.assertEqual((td / "out" / "inner.txt").read_bytes(),
                             b"hello restore\n")

    def test_worker_source_has_authed_download_route(self):
        src = (Path(FILES) / "backup_worker.js").read_text()
        self.assertIn('req.method === "GET"', src)
        self.assertIn("env.BUCKET.get(key)", src)
        self.assertIn("x-upload-token", src)

if __name__ == "__main__":
    unittest.main()


class ManifestIndex(unittest.TestCase):
    """Lane 4475 slice 2: the local manifest index is itself backed
    up, so losing the machine does not lose the restore index."""

    def _index_env(self, td):
        td = Path(td)
        manifest_path = td / "r2_backup_manifest.jsonl"
        manifest_path.write_text(
            json.dumps(entry()) + "\n"
            + json.dumps({"key": "goat-backup/runs/x.tar.xz"}) + "\n")
        uploaded = {}

        def fake_upload(path, key, token):
            blob = Path(path).read_bytes()
            uploaded[key] = blob
            return {"size": len(blob),
                    "etag": hashlib.md5(blob).hexdigest()}

        def fake_list():
            return [{"key": k, "size": len(v),
                     "etag": hashlib.md5(v).hexdigest()}
                    for k, v in uploaded.items()]

        patches = [
            mock.patch.object(r2, "MANIFEST", manifest_path),
            mock.patch.object(r2, "LOG", td / "r2.log"),
            mock.patch.object(
                r2, "mint", lambda keys: {k: "tok" for k in keys}),
            mock.patch.object(r2, "upload", fake_upload),
            mock.patch.object(r2, "list_r2", fake_list),
        ]
        return manifest_path, uploaded, patches

    def test_index_object_bytes_hash_match_local_index(self):
        with tempfile.TemporaryDirectory() as td:
            manifest_path, uploaded, patches = self._index_env(td)
            for p in patches:
                p.start()
            try:
                result = r2.upload_manifest_index(day="2026-12-28")
            finally:
                for p in patches:
                    p.stop()
            key = "goat-backup/manifest-index/2026-12-28.jsonl"
            self.assertEqual(result["key"], key)
            self.assertIn(key, uploaded)
            self.assertEqual(
                hashlib.sha256(uploaded[key]).hexdigest(),
                hashlib.sha256(manifest_path.read_bytes()).hexdigest())
            # The index gains no entry for itself.
            self.assertNotIn(b"manifest-index", uploaded[key])

    def test_missing_local_index_refuses_before_mint(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            minted = []
            with mock.patch.object(r2, "MANIFEST", td / "absent.jsonl"), \
                    mock.patch.object(r2, "LOG", td / "r2.log"), \
                    mock.patch.object(
                        r2, "mint",
                        lambda keys: minted.append(keys) or {}):
                with self.assertRaises(RuntimeError):
                    r2.upload_manifest_index(day="2026-12-28")
            self.assertEqual(minted, [])

    def _verify_only(self, td, extra_objects):
        td = Path(td)
        manifest_path = td / "r2_backup_manifest.jsonl"
        manifest_path.write_text(json.dumps(entry()) + "\n")
        with mock.patch.object(r2, "MANIFEST", manifest_path), \
                mock.patch.object(r2, "LOG", td / "r2.log"), \
                mock.patch.object(
                    r2, "list_r2",
                    lambda: objects() + extra_objects):
            return r2.verify_only()

    def test_verify_only_names_missing_index_object(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(self._verify_only(td, []), 1)

    def test_verify_only_passes_with_index_object(self):
        with tempfile.TemporaryDirectory() as td:
            index = [{"key": "goat-backup/manifest-index/"
                             "2026-12-28.jsonl",
                      "size": 10, "etag": "ei"}]
            self.assertEqual(self._verify_only(td, index), 0)


class DbSnapshotDatedKeys(unittest.TestCase):
    """Lane 4475 slice 3: dated keys, latest pointer, retention."""

    def _env(self, td):
        td = Path(td)
        uploaded = {}

        def fake_upload(path, key, token):
            blob = Path(path).read_bytes()
            uploaded[key] = blob
            return {"size": len(blob),
                    "etag": hashlib.md5(blob).hexdigest()}

        def fake_list():
            return [{"key": k, "size": len(v),
                     "etag": hashlib.md5(v).hexdigest()}
                    for k, v in uploaded.items()]

        logs = []
        patches = [
            mock.patch.object(r2.base, "STAGING", td),
            mock.patch.object(r2, "MANIFEST",
                              td / "r2_backup_manifest.jsonl"),
            mock.patch.object(r2, "LOG", td / "r2.log"),
            mock.patch.object(
                r2, "mint", lambda keys: {k: "tok" for k in keys}),
            mock.patch.object(r2, "upload", fake_upload),
            mock.patch.object(r2, "list_r2", fake_list),
            mock.patch.object(r2, "log", logs.append),
        ]
        return uploaded, logs, patches

    def test_two_snapshots_different_dates_both_listed(self):
        with tempfile.TemporaryDirectory() as td:
            uploaded, logs, patches = self._env(td)
            for p in patches:
                p.start()
            try:
                first = Path(td) / "one.db.xz"
                first.write_bytes(b"first snapshot")
                r2.upload_db_snapshot(first, "2026-12-27")
                second = Path(td) / "two.db.xz"
                second.write_bytes(b"second snapshot, longer")
                man = r2.upload_db_snapshot(second, "2026-12-28")
            finally:
                for p in patches:
                    p.stop()
            key_one = "goat-backup/db/goat_history-2026-12-27.db.xz"
            key_two = "goat-backup/db/goat_history-2026-12-28.db.xz"
            self.assertIn(key_one, uploaded)
            self.assertIn(key_two, uploaded)
            self.assertEqual(uploaded[key_one], b"first snapshot")
            self.assertEqual(man["key"], key_two)
            self.assertEqual(man["snapshot_kind"], "db-daily")
            pointer = json.loads(
                uploaded["goat-backup/goat_history.latest.json"])
            self.assertEqual(pointer["key"], key_two)
            self.assertEqual(pointer["backup_day"], "2026-12-28")
            self.assertEqual(
                pointer["sha256"],
                hashlib.sha256(b"second snapshot, longer")
                .hexdigest())
            self.assertEqual(pointer["retention_snapshots"], 14)

    def test_bad_day_refuses_before_mint(self):
        minted = []
        with mock.patch.object(
                r2, "mint",
                lambda keys: minted.append(keys) or {}):
            for bad in ("../2026-12-28", "2026-2-8", "not-a-date",
                        "2026-02-30"):
                with self.assertRaises(RuntimeError):
                    r2.upload_db_snapshot(Path("x.db.xz"), bad)
        self.assertEqual(minted, [])

    def test_skip_reads_newest_dated_entry(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            db = td / "goat_history.db"
            db.write_bytes(b"db bytes")
            stat = db.stat()
            sidecar = td / "db_snapshot_source.json"
            sidecar.write_text(json.dumps({
                "source_size": stat.st_size,
                "source_mtime_ns": stat.st_mtime_ns,
                "source_sha256": "unused",
                "snapshot_sha256": "newest-sha"}))
            man = {
                "goat-backup/db/goat_history-2026-12-27.db.xz": {
                    "key": "goat-backup/db/"
                           "goat_history-2026-12-27.db.xz",
                    "snapshot_kind": "db-daily",
                    "backup_day": "2026-12-27",
                    "sha256": "older-sha"},
                "goat-backup/db/goat_history-2026-12-28.db.xz": {
                    "key": "goat-backup/db/"
                           "goat_history-2026-12-28.db.xz",
                    "snapshot_kind": "db-daily",
                    "backup_day": "2026-12-28",
                    "sha256": "newest-sha"},
            }
            with mock.patch.object(r2.base, "DB_PATH", db), \
                    mock.patch.object(
                        r2, "_db_source_sidecar_path",
                        lambda: sidecar), \
                    mock.patch.object(r2, "log", lambda m: None):
                self.assertTrue(r2.db_snapshot_skip(man))

    def test_retention_warns_and_deletes_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            uploaded, logs, patches = self._env(td)
            for p in patches:
                p.start()
            try:
                for day in range(1, 16):
                    src = Path(td) / f"snap{day}.db.xz"
                    src.write_bytes(f"snapshot {day}".encode())
                    r2.upload_db_snapshot(
                        src, f"2026-12-{day:02d}")
            finally:
                for p in patches:
                    p.stop()
            dated = [k for k in uploaded
                     if k.startswith("goat-backup/db/")
                     and k.endswith(".db.xz")]
            self.assertEqual(len(dated), 15)
            self.assertTrue(any(
                "WARN dated db snapshots 15 > 14" in line
                for line in logs))
