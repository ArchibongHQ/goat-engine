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

    # Head freshness: the daily bundle must bind fetched origin main,
    # never the shared checkout local head alone. Temporary bare
    # origin and clones only, no network, no shared checkout.
    def _git(self, repo, *args):
        import subprocess
        return subprocess.run(
            ["git", "-C", str(repo), *args], capture_output=True,
            text=True, check=True).stdout.strip()

    def _make_repos(self, td):
        import subprocess
        seed = td / "seed"; seed.mkdir()
        self._git(seed, "init", "-q", "-b", "main")
        self._git(seed, "config", "user.email", "t@t")
        self._git(seed, "config", "user.name", "t")
        (seed / "f.txt").write_text("one\n")
        self._git(seed, "add", "f.txt")
        self._git(seed, "commit", "-qm", "one")
        head1 = self._git(seed, "rev-parse", "HEAD")
        origin = td / "origin.git"
        subprocess.run(["git", "clone", "-q", "--bare", str(seed),
                        str(origin)], check=True, capture_output=True)
        self._git(seed, "remote", "add", "origin", str(origin))
        work = td / "work"
        subprocess.run(["git", "clone", "-q", str(origin), str(work)],
                       check=True, capture_output=True)
        self._git(work, "config", "user.email", "t@t")
        self._git(work, "config", "user.name", "t")
        return seed, origin, work, head1

    def _advance_origin(self, seed, text):
        (seed / "f.txt").write_text(text)
        self._git(seed, "add", "f.txt")
        self._git(seed, "commit", "-qm", text.strip())
        self._git(seed, "push", "-q", "origin", "main")
        return self._git(seed, "rev-parse", "HEAD")

    def _run_bundle(self, td, work, manifest_dict, uploads):
        staging = td / "staging"; staging.mkdir(exist_ok=True)
        hidden = td / "hidden"; hidden.mkdir(exist_ok=True)

        def fake_upload(path, key, extra=None):
            uploads.append((key, dict(extra or {})))
            return {"key": key, **(extra or {})}

        with mock.patch.object(r2.base, "STAGING", staging), \
                mock.patch.object(r2, "HIDDEN", hidden), \
                mock.patch.object(r2, "manifest",
                                  lambda: dict(manifest_dict)), \
                mock.patch.object(r2, "upload_split", fake_upload), \
                mock.patch.object(r2, "log", lambda m: None):
            return r2.repo_bundle(str(work), "2027-01-01")

    def test_stale_local_main_binds_fetched_origin_main(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            seed, origin, work, head1 = self._make_repos(td)
            head2 = self._advance_origin(seed, "two\n")
            uploads = []
            man = self._run_bundle(td, work, {}, uploads)
            self.assertEqual(
                man["key"],
                f"goat-backup/repo/2027-01-01-{head2[:12]}.tar.xz")
            self.assertEqual(man["repo_head_sha"], head1)
            self.assertEqual(man["origin_main_sha"], head2)
            stage = td / "staging" / "repo-bundle-2027-01-01"
            self.assertEqual((stage / "HEAD.txt").read_text().strip(),
                             head1)
            self.assertEqual(
                (stage / "ORIGIN-MAIN.txt").read_text().strip(), head2)
            heads = self._git(work, "bundle", "list-heads",
                              str(stage / "goat-engine.bundle"))
            self.assertIn(f"{head2} refs/remotes/origin/main", heads)

    def test_fetch_failure_refuses_by_name_no_upload(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            seed, origin, work, head1 = self._make_repos(td)
            self._git(work, "remote", "set-url", "origin",
                      str(td / "missing.git"))
            uploads = []
            with self.assertRaisesRegex(RuntimeError,
                                        "origin main not fetched"):
                self._run_bundle(td, work, {}, uploads)
            self.assertEqual(uploads, [])

    def test_missing_origin_main_ref_refuses_by_name(self):
        import subprocess
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            seed, origin, work, head1 = self._make_repos(td)
            real_run = subprocess.run

            def fake_run(cmd, **kw):
                if cmd[-2:] == ["rev-parse", "refs/remotes/origin/main"]:
                    return subprocess.CompletedProcess(
                        cmd, 1, stdout="", stderr="unknown revision")
                return real_run(cmd, **kw)

            uploads = []
            with mock.patch.object(r2.subprocess, "run", fake_run):
                with self.assertRaisesRegex(RuntimeError,
                                            "origin main not fetched"):
                    self._run_bundle(td, work, {}, uploads)
            self.assertEqual(uploads, [])

    def test_bundle_missing_fetched_sha_refuses_before_upload(self):
        import subprocess
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            seed, origin, work, head1 = self._make_repos(td)
            real_run = subprocess.run

            def fake_run(cmd, **kw):
                if "list-heads" in cmd:
                    return subprocess.CompletedProcess(
                        cmd, 0, stdout=f"{'0' * 40} refs/heads/main\n",
                        stderr="")
                return real_run(cmd, **kw)

            uploads = []
            with mock.patch.object(r2.subprocess, "run", fake_run):
                with self.assertRaisesRegex(
                        RuntimeError, "bundle missing origin main"):
                    self._run_bundle(td, work, {}, uploads)
            self.assertEqual(uploads, [])

    def test_honest_twin_local_equals_origin_succeeds(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            seed, origin, work, head1 = self._make_repos(td)
            uploads = []
            man = self._run_bundle(td, work, {}, uploads)
            self.assertEqual(
                man["key"],
                f"goat-backup/repo/2027-01-01-{head1[:12]}.tar.xz")
            self.assertEqual(man["repo_head_sha"], head1)
            stage = td / "staging" / "repo-bundle-2027-01-01"
            self.assertEqual((stage / "HEAD.txt").read_text().strip(),
                             head1)

    def test_same_day_rerun_after_origin_advances_new_bundle(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            seed, origin, work, head1 = self._make_repos(td)
            uploads = []
            man1 = self._run_bundle(td, work, {}, uploads)
            head2 = self._advance_origin(seed, "two\n")
            man2 = self._run_bundle(td, work, {man1["key"]: man1},
                                    uploads)
            self.assertIsNotNone(man2)
            self.assertEqual(
                man2["key"],
                f"goat-backup/repo/2027-01-01-{head2[:12]}.tar.xz")
            self.assertEqual(len(uploads), 2)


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

    def _synthetic_archive(self, encryption=None):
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
        if encryption is not None:
            entry["encryption"] = encryption
        return chunks, entry

    def _run_restore(self, td, chunks, entry, served=None):
        served = served or chunks
        def fake_download(key, token, dest):
            Path(dest).write_bytes(served[key])
        with mock.patch.object(r2, "manifest",
                               return_value={entry["key"]: entry}), \
                mock.patch.object(r2, "list_r2", return_value=[
                    {"key": p["key"], "size": p["size"], "etag": "e"}
                    for p in entry["parts"]]), \
                mock.patch.object(r2, "mint",
                                  return_value={k: "t" for k in chunks}), \
                mock.patch.object(r2, "download_part", fake_download), \
                mock.patch.object(r2, "LOG", td / "log"):
            return r2.restore_download(entry["key"], td / "out")

    def test_tampered_part_refused_and_nothing_extracted(self):
        chunks, entry = self._synthetic_archive()
        served = dict(chunks)
        bad = bytearray(served["goat-backup/runs/x.tar.xz.part001"])
        bad[0] ^= 0xFF
        served["goat-backup/runs/x.tar.xz.part001"] = bytes(bad)
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rc = self._run_restore(td, chunks, entry, served=served)
            self.assertEqual(rc, 1)
            self.assertFalse((td / "out" / "inner.txt").exists())
            self.assertFalse((td / "out" / "x.tar.xz").exists())
            self.assertIn("sha256 mismatch",
                          (td / "log").read_text())

    def test_unencrypted_archive_restore_warns_as_limit(self):
        chunks, entry = self._synthetic_archive()
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rc = self._run_restore(td, chunks, entry)
            self.assertEqual(rc, 0)
            log_text = (td / "log").read_text()
            self.assertIn("unencrypted", log_text)
            self.assertIn("warning", log_text)
        enc = {"algorithm": "aes-256-gcm",
               "key_source": "secure-vault", "key_id": "k1"}
        chunks, entry = self._synthetic_archive(encryption=enc)
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rc = self._run_restore(td, chunks, entry)
            self.assertEqual(rc, 0)
            self.assertNotIn("unencrypted", (td / "log").read_text())

    def _archive_with_members(self, members):
        import io, tarfile
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:xz") as tf:
            for name, kind, linkname, data in members:
                info = tarfile.TarInfo(name)
                info.type = kind
                info.linkname = linkname
                info.size = len(data)
                tf.addfile(info, io.BytesIO(data) if data else None)
        blob = buf.getvalue()
        half = len(blob) // 2
        chunks = {"goat-backup/runs/x.tar.xz.part000": blob[:half],
                  "goat-backup/runs/x.tar.xz.part001": blob[half:]}
        entry = {"key": "goat-backup/runs/x.tar.xz", "size": len(blob),
                 "sha256": hashlib.sha256(blob).hexdigest(),
                 "parts": [{"key": k, "size": len(v),
                            "sha256": hashlib.sha256(v).hexdigest(),
                            "etag": "e"} for k, v in chunks.items()]}
        return chunks, entry

    def test_hostile_members_refused_cleanly_no_partial(self):
        import tarfile
        good = ("inner.txt", tarfile.REGTYPE, "", b"hello restore\n")
        hostile = [
            ("../escape.txt", tarfile.REGTYPE, "", b"x"),
            ("a/../../escape.txt", tarfile.REGTYPE, "", b"x"),
            ("a/../inner.txt", tarfile.REGTYPE, "", b"x"),
            ("/abs.txt", tarfile.REGTYPE, "", b"x"),
            ("link", tarfile.SYMTYPE, "/etc/passwd", b""),
            ("link", tarfile.SYMTYPE, "../outside", b""),
            ("hard", tarfile.LNKTYPE, "../outside", b""),
            ("hard", tarfile.LNKTYPE, "/etc/passwd", b""),
            ("dev", tarfile.CHRTYPE, "", b""),
            ("dev", tarfile.BLKTYPE, "", b""),
            ("fifo", tarfile.FIFOTYPE, "", b""),
            ("../" + "x" * 200 + "\nINJECTED LOG LINE",
             tarfile.REGTYPE, "", b"x"),
        ]
        for member in hostile:
            with self.subTest(member=member[0], kind=member[1]):
                chunks, entry = self._archive_with_members(
                    [good, member])
                with tempfile.TemporaryDirectory() as td:
                    td = Path(td)
                    rc = self._run_restore(td, chunks, entry)
                    self.assertEqual(rc, 1)
                    self.assertIn("hostile archive member",
                                  (td / "log").read_text())
                    # No partial extraction, nothing outside, and
                    # the joined archive does not claim success.
                    self.assertFalse((td / "out" / "inner.txt").exists())
                    self.assertFalse((td / "escape.txt").exists())
                    self.assertFalse((td / "out" / "x.tar.xz").exists())
                    self.assertFalse((td / "out" / "link").exists())
                    self.assertFalse((td / "out" / "hard").exists())
                    # A hostile name cannot shape the log: injected
                    # text never appears as its own log line.
                    for line in (td / "log").read_text().splitlines():
                        self.assertFalse(
                            line.startswith("INJECTED LOG LINE"))

    def test_preexisting_target_refused_original_kept(self):
        import tarfile
        # Overwrite-then-fail order from lane 1159: pre.txt would
        # be overwritten before the clash member fails part-way.
        members = [
            ("pre.txt", tarfile.REGTYPE, "", b"new content\n"),
            ("clash", tarfile.REGTYPE, "", b"x"),
        ]
        chunks, entry = self._archive_with_members(members)
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            out = td / "out"
            (out / "clash").mkdir(parents=True)
            (out / "clash" / "keep.txt").write_bytes(b"keep\n")
            (out / "pre.txt").write_bytes(b"original\n")
            rc = self._run_restore(td, chunks, entry)
            self.assertEqual(rc, 1)
            self.assertIn("already exists", (td / "log").read_text())
            self.assertEqual((out / "pre.txt").read_bytes(),
                             b"original\n")
            self.assertEqual((out / "clash" / "keep.txt").read_bytes(),
                             b"keep\n")
            self.assertFalse((out / "x.tar.xz").exists())

    def test_preexisting_target_refused_even_if_restore_would_work(self):
        import tarfile
        members = [("inner.txt", tarfile.REGTYPE, "",
                    b"new content\n")]
        chunks, entry = self._archive_with_members(members)
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            out = td / "out"
            out.mkdir(parents=True)
            (out / "inner.txt").write_bytes(b"original\n")
            rc = self._run_restore(td, chunks, entry)
            self.assertEqual(rc, 1)
            self.assertIn("already exists", (td / "log").read_text())
            self.assertEqual((out / "inner.txt").read_bytes(),
                             b"original\n")
            self.assertFalse((out / "x.tar.xz").exists())

    def test_preexisting_file_as_parent_refused_original_kept(self):
        import tarfile
        members = [("sub/inner.txt", tarfile.REGTYPE, "", b"x")]
        chunks, entry = self._archive_with_members(members)
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            out = td / "out"
            out.mkdir(parents=True)
            (out / "sub").write_bytes(b"original\n")
            rc = self._run_restore(td, chunks, entry)
            self.assertEqual(rc, 1)
            self.assertIn("already exists", (td / "log").read_text())
            self.assertEqual((out / "sub").read_bytes(), b"original\n")
            self.assertFalse((out / "x.tar.xz").exists())

    def test_preexisting_link_as_parent_refused_original_kept(self):
        import tarfile
        members = [("sub/inner.txt", tarfile.REGTYPE, "", b"x")]
        chunks, entry = self._archive_with_members(members)
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            out = td / "out"
            elsewhere = td / "elsewhere"
            elsewhere.mkdir(parents=True)
            out.mkdir(parents=True)
            (out / "sub").symlink_to(elsewhere, target_is_directory=True)
            rc = self._run_restore(td, chunks, entry)
            self.assertEqual(rc, 1)
            self.assertIn("already exists", (td / "log").read_text())
            self.assertFalse((elsewhere / "inner.txt").exists())
            self.assertFalse((out / "x.tar.xz").exists())

    def test_preexisting_archive_file_refused_original_kept(self):
        import tarfile
        members = [("inner.txt", tarfile.REGTYPE, "", b"x")]
        chunks, entry = self._archive_with_members(members)
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            out = td / "out"
            out.mkdir(parents=True)
            (out / "x.tar.xz").write_bytes(b"original\n")
            rc = self._run_restore(td, chunks, entry)
            self.assertEqual(rc, 1)
            self.assertIn("already exists", (td / "log").read_text())
            self.assertEqual((out / "x.tar.xz").read_bytes(),
                             b"original\n")
            self.assertFalse((out / "inner.txt").exists())

    def test_directory_member_on_existing_directory_allowed(self):
        import tarfile
        members = [
            ("sub", tarfile.DIRTYPE, "", b""),
            ("sub/inner.txt", tarfile.REGTYPE, "", b"hello\n"),
        ]
        chunks, entry = self._archive_with_members(members)
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (td / "out" / "sub").mkdir(parents=True)
            rc = self._run_restore(td, chunks, entry)
            self.assertEqual(rc, 0)
            self.assertEqual((td / "out" / "sub" / "inner.txt")
                             .read_bytes(), b"hello\n")

    def test_implicit_parent_dirs_cleaned_on_partway_failure(self):
        import tarfile
        # The nested file creates implicit parent folders, then a
        # file member landing on one of those folders fails
        # part-way. No empty implicit folder may remain.
        members = [
            ("nest/deep/file.txt", tarfile.REGTYPE, "", b"x"),
            ("nest/deep", tarfile.REGTYPE, "", b"x"),
        ]
        chunks, entry = self._archive_with_members(members)
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rc = self._run_restore(td, chunks, entry)
            self.assertEqual(rc, 1)
            self.assertFalse((td / "out" / "nest").exists())
            self.assertFalse((td / "out" / "x.tar.xz").exists())

    def test_unreadable_archive_refused_cleanly(self):
        blob = b"not a tar archive at all"
        chunks = {"goat-backup/runs/x.tar.xz.part000": blob}
        entry = {"key": "goat-backup/runs/x.tar.xz", "size": len(blob),
                 "sha256": hashlib.sha256(blob).hexdigest(),
                 "parts": [{"key": k, "size": len(v),
                            "sha256": hashlib.sha256(v).hexdigest(),
                            "etag": "e"} for k, v in chunks.items()]}
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rc = self._run_restore(td, chunks, entry)
            self.assertEqual(rc, 1)
            self.assertIn("unreadable archive",
                          (td / "log").read_text())
            self.assertFalse((td / "out" / "x.tar.xz").exists())

    def _assert_link_refused(self, members, setup, kept):
        chunks, entry = self._archive_with_members(members)
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            out = td / "out"
            out.mkdir(parents=True)
            setup(out)
            rc = self._run_restore(td, chunks, entry)
            self.assertEqual(rc, 1)
            self.assertIn("refused", (td / "log").read_text())
            for rel, data in kept.items():
                self.assertEqual((out / rel).read_bytes(), data)
            self.assertFalse((out / "x.tar.xz").exists())
            self.assertFalse((out / "link").exists()
                             or (out / "link").is_symlink())
            self.assertFalse((out / "hard").exists())

    def test_symlink_member_write_through_refused(self):
        import tarfile
        members = [
            ("link", tarfile.SYMTYPE, "sub", b""),
            ("link/keep.txt", tarfile.REGTYPE, "", b"OVERWRITTEN"),
        ]
        def setup(out):
            (out / "sub").mkdir()
            (out / "sub" / "keep.txt").write_bytes(b"original\n")
        self._assert_link_refused(
            members, setup, {"sub/keep.txt": b"original\n"})

    def test_symlink_to_dot_write_through_refused(self):
        import tarfile
        members = [
            ("link", tarfile.SYMTYPE, ".", b""),
            ("link/keep.txt", tarfile.REGTYPE, "", b"OVERWRITTEN"),
        ]
        def setup(out):
            (out / "keep.txt").write_bytes(b"original\n")
        self._assert_link_refused(
            members, setup, {"keep.txt": b"original\n"})

    def test_nested_symlink_write_through_refused(self):
        import tarfile
        members = [
            ("a", tarfile.DIRTYPE, "", b""),
            ("a/link", tarfile.SYMTYPE, "../sub", b""),
            ("a/link/keep.txt", tarfile.REGTYPE, "", b"OVERWRITTEN"),
        ]
        def setup(out):
            (out / "sub").mkdir()
            (out / "sub" / "keep.txt").write_bytes(b"original\n")
        chunks, entry = self._archive_with_members(members)
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            out = td / "out"
            out.mkdir(parents=True)
            setup(out)
            rc = self._run_restore(td, chunks, entry)
            self.assertEqual(rc, 1)
            self.assertEqual((out / "sub" / "keep.txt").read_bytes(),
                             b"original\n")
            self.assertFalse((out / "a").exists())
            self.assertFalse((out / "x.tar.xz").exists())

    def test_hardlink_to_preexisting_then_duplicate_refused(self):
        import tarfile
        members = [
            ("hard", tarfile.LNKTYPE, "keep.txt", b""),
            ("hard", tarfile.REGTYPE, "", b"OVERWRITTEN"),
        ]
        def setup(out):
            (out / "keep.txt").write_bytes(b"original\n")
        self._assert_link_refused(
            members, setup, {"keep.txt": b"original\n"})

    def test_duplicate_member_target_refused(self):
        import tarfile
        members = [
            ("inner.txt", tarfile.REGTYPE, "", b"first\n"),
            ("./inner.txt", tarfile.REGTYPE, "", b"second\n"),
        ]
        chunks, entry = self._archive_with_members(members)
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rc = self._run_restore(td, chunks, entry)
            self.assertEqual(rc, 1)
            self.assertFalse((td / "out" / "inner.txt").exists())

    def test_lawful_symlink_and_hardlink_still_restore(self):
        import tarfile
        members = [
            ("sub", tarfile.DIRTYPE, "", b""),
            ("sub", tarfile.DIRTYPE, "", b""),
            ("sub/inner.txt", tarfile.REGTYPE, "", b"hello\n"),
            ("link", tarfile.SYMTYPE, "sub/inner.txt", b""),
            ("hard", tarfile.LNKTYPE, "sub/inner.txt", b""),
        ]
        chunks, entry = self._archive_with_members(members)
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            rc = self._run_restore(td, chunks, entry)
            self.assertEqual(rc, 0)
            out = td / "out"
            self.assertEqual((out / "link").read_bytes(), b"hello\n")
            self.assertEqual((out / "hard").read_bytes(), b"hello\n")

    def test_worker_source_has_authed_download_route(self):
        src = (Path(FILES) / "backup_worker.js").read_text()
        self.assertIn('req.method === "GET"', src)
        self.assertIn("env.BUCKET.get(key)", src)
        self.assertIn("x-upload-token", src)

class RestoreDrillLocal(unittest.TestCase):
    """Local restore drill: a downloaded archive drills with no
    credential, no mint, no object list, and no manifest."""

    def setUp(self):
        # The drill logs through the module LOG path. Point it at a
        # temp file so tests never read or write the real backup
        # log, and never depend on its folder existing (it does not
        # exist on a clean hosted runner).
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.object(r2, "LOG", Path(tmp.name) / "log")
        patcher.start()
        self.addCleanup(patcher.stop)

    def _archive(self, td, members):
        import io, tarfile
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:xz") as tf:
            for name, kind, link, data in members:
                info = tarfile.TarInfo(name)
                info.type = kind
                info.linkname = link
                info.size = len(data) if kind == tarfile.REGTYPE else 0
                tf.addfile(info, io.BytesIO(data)
                           if kind == tarfile.REGTYPE else None)
        path = td / "drill.tar.xz"
        path.write_bytes(buf.getvalue())
        return path

    def _good(self, td):
        import tarfile
        return self._archive(td, [
            ("sub", tarfile.DIRTYPE, "", b""),
            ("sub/inner.txt", tarfile.REGTYPE, "", b"hello drill\n"),
        ])

    def test_good_archive_extracts_without_credential(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            archive = self._good(td)
            sha = hashlib.sha256(archive.read_bytes()).hexdigest()
            with mock.patch.object(r2, "mint",
                                   side_effect=AssertionError("mint")), \
                 mock.patch.object(r2, "list_r2",
                                   side_effect=AssertionError("list")):
                rc = r2.restore_drill_local(archive, td / "out", sha)
            self.assertEqual(rc, 0)
            self.assertEqual((td / "out/sub/inner.txt").read_bytes(),
                             b"hello drill\n")
            self.assertTrue(archive.exists())

    def test_sha_mismatch_refuses_nothing_extracted(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            archive = self._good(td)
            rc = r2.restore_drill_local(archive, td / "out", "0" * 64)
            self.assertEqual(rc, 1)
            self.assertFalse((td / "out/sub/inner.txt").exists())
            self.assertTrue(archive.exists())

    def test_hostile_member_refuses_archive_kept(self):
        import tarfile
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            archive = self._archive(td, [
                ("inner.txt", tarfile.REGTYPE, "", b"x"),
                ("../escape.txt", tarfile.REGTYPE, "", b"x"),
            ])
            rc = r2.restore_drill_local(archive, td / "out")
            self.assertEqual(rc, 1)
            self.assertFalse((td / "out/inner.txt").exists())
            self.assertFalse((td / "escape.txt").exists())
            self.assertTrue(archive.exists())

    def test_existing_target_refuses_nothing_overwritten(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            archive = self._good(td)
            target = td / "out/sub/inner.txt"
            target.parent.mkdir(parents=True)
            target.write_bytes(b"keep me\n")
            rc = r2.restore_drill_local(archive, td / "out")
            self.assertEqual(rc, 1)
            self.assertEqual(target.read_bytes(), b"keep me\n")

    def test_member_count_over_cap_refuses_nothing_extracted(self):
        import tarfile
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            archive = self._archive(td, [
                ("a.txt", tarfile.REGTYPE, "", b"a"),
                ("b.txt", tarfile.REGTYPE, "", b"b"),
                ("c.txt", tarfile.REGTYPE, "", b"c"),
            ])
            with mock.patch.object(r2, "MAX_RESTORE_MEMBERS", 2):
                rc = r2.restore_drill_local(archive, td / "out")
            self.assertEqual(rc, 1)
            self.assertFalse((td / "out/a.txt").exists())
            self.assertTrue(archive.exists())

    def test_extracted_size_over_cap_refuses_nothing_extracted(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            archive = self._good(td)
            with mock.patch.object(
                    r2, "MAX_RESTORE_EXTRACTED_BYTES", 4):
                rc = r2.restore_drill_local(archive, td / "out")
            self.assertEqual(rc, 1)
            self.assertFalse((td / "out/sub/inner.txt").exists())
            self.assertTrue(archive.exists())

    def test_extracted_size_over_free_space_refuses(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            archive = self._good(td)
            with mock.patch.object(
                    r2.shutil, "disk_usage",
                    return_value=mock.Mock(free=1)):
                rc = r2.restore_drill_local(archive, td / "out")
            self.assertEqual(rc, 1)
            self.assertFalse((td / "out/sub/inner.txt").exists())
            self.assertTrue(archive.exists())

    def _pax_archive(self, td, comment_len, count=1):
        import io, tarfile
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:xz",
                          format=tarfile.PAX_FORMAT) as tf:
            for i in range(count):
                info = tarfile.TarInfo(f"f{i}.txt")
                info.size = 1
                info.pax_headers = {"comment": "x" * comment_len}
                tf.addfile(info, io.BytesIO(b"x"))
        path = td / "drill.tar.xz"
        path.write_bytes(buf.getvalue())
        return path

    def test_oversized_pax_header_refuses_nothing_extracted(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            archive = self._pax_archive(td, 5000)
            with mock.patch.object(r2, "LOG", td / "log"), \
                 mock.patch.object(r2, "MAX_RESTORE_HEADER_BYTES",
                                   1024, create=True):
                rc = r2.restore_drill_local(archive, td / "out")
            self.assertEqual(rc, 1)
            self.assertFalse((td / "out/f0.txt").exists())
            self.assertIn("header", (td / "log").read_text())
            self.assertTrue(archive.exists())

    def test_oversized_gnu_longname_refuses_nothing_extracted(self):
        import io, tarfile
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            name = "/".join(["a" * 100] * 30) + "/f.txt"
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w:xz",
                              format=tarfile.GNU_FORMAT) as tf:
                info = tarfile.TarInfo(name)
                info.size = 1
                tf.addfile(info, io.BytesIO(b"x"))
            archive = td / "drill.tar.xz"
            archive.write_bytes(buf.getvalue())
            with mock.patch.object(r2, "LOG", td / "log"), \
                 mock.patch.object(r2, "MAX_RESTORE_HEADER_BYTES",
                                   1024, create=True):
                rc = r2.restore_drill_local(archive, td / "out")
            self.assertEqual(rc, 1)
            self.assertFalse((td / "out").exists()
                             and any((td / "out").rglob("f.txt")))
            self.assertIn("header", (td / "log").read_text())

    def test_many_small_headers_over_scan_cap_refuse(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            archive = self._pax_archive(td, 400, count=20)
            with mock.patch.object(r2, "LOG", td / "log"), \
                 mock.patch.object(
                     r2, "MAX_RESTORE_HEADER_SCAN_BYTES", 8192,
                     create=True):
                rc = r2.restore_drill_local(archive, td / "out")
            self.assertEqual(rc, 1)
            self.assertFalse((td / "out/f0.txt").exists())
            self.assertIn("header", (td / "log").read_text())

    def test_small_pax_header_still_restores(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            archive = self._pax_archive(td, 100)
            with mock.patch.object(r2, "LOG", td / "log"), \
                 mock.patch.object(r2, "MAX_RESTORE_HEADER_BYTES",
                                   1024, create=True), \
                 mock.patch.object(
                     r2, "MAX_RESTORE_HEADER_SCAN_BYTES", 65536,
                     create=True):
                rc = r2.restore_drill_local(archive, td / "out")
            self.assertEqual(rc, 0)
            self.assertEqual((td / "out/f0.txt").read_bytes(), b"x")

    def test_archive_exactly_at_caps_still_restores(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            archive = self._good(td)
            with mock.patch.object(r2, "MAX_RESTORE_MEMBERS", 2), \
                 mock.patch.object(
                     r2, "MAX_RESTORE_EXTRACTED_BYTES",
                     len(b"hello drill\n")), \
                 mock.patch.object(
                     r2.shutil, "disk_usage",
                     return_value=mock.Mock(
                         free=r2.RESTORE_FREE_RESERVE_BYTES
                         + len(b"hello drill\n"))):
                rc = r2.restore_drill_local(archive, td / "out")
            self.assertEqual(rc, 0)
            self.assertEqual((td / "out/sub/inner.txt").read_bytes(),
                             b"hello drill\n")

    def test_missing_and_wrong_name_refuse(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            self.assertEqual(
                r2.restore_drill_local(td / "nope.tar.xz", td / "out"), 1)
            plain = td / "plain.xz"
            plain.write_bytes(b"x")
            self.assertEqual(
                r2.restore_drill_local(plain, td / "out"), 1)
            archive = self._good(td)
            self.assertEqual(
                r2.restore_drill_local(archive, td / "out", "zz"), 1)

    def test_missing_log_folder_does_not_mask_drill_result(self):
        # A log path whose folder does not exist (clean runner, or
        # the hidden folder was moved) must not turn a refusal or
        # a success into a crash. Logging is best effort; the
        # printed line still reaches the caller.
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            archive = self._good(td)
            missing = td / "no-such-folder" / "r2_backup.log"
            with mock.patch.object(r2, "LOG", missing):
                self.assertEqual(
                    r2.restore_drill_local(td / "nope.tar.xz",
                                           td / "out"), 1)
                self.assertEqual(
                    r2.restore_drill_local(archive, td / "out2"), 0)

    def test_archive_name_cannot_forge_a_log_line(self):
        # A newline in the archive name must not shape the log:
        # the age check trusts a clean done line, so a forged one
        # could make a stale backup look fresh.
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            forged = ("x\n2026-12-30T00:00:00+00:00 done "
                      "uploaded=[] failed=[]\n.tar.xz")
            rc = r2.restore_drill_local(td / forged, td / "out")
            self.assertEqual(rc, 1)
            lines = Path(r2.LOG).read_text().splitlines()
            self.assertEqual(len(lines), 1)
            # The age check fallback trusts any line holding a
            # clean done marker, so the forged marker must not
            # survive into the log in any form.
            self.assertFalse(any(
                " done " in line and "failed=[]" in line
                for line in lines))

if __name__ == "__main__":
    unittest.main()
