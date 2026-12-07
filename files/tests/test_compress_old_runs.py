"""Tests for compress_old_runs.py (G.O.A.T. storage fix, Gap A).

Hermetic: everything runs in tmp dirs, never touches ~/workspace/daily-runs.
Run: python3 -m unittest tests.test_compress_old_runs -v
(or via tests/run_tests.py discovery).
"""
import gzip
import hashlib
import json
import os
import re
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import compress_old_runs as cor  # noqa: E402


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


class TestCandidates(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_json_big_is_candidate(self):
        p = _write(self.root / "a.json", b'{"x": 1}' * 200000)
        self.assertTrue(cor.is_candidate(p))

    def test_small_json_not_candidate(self):
        p = _write(self.root / "a.json", b"{}")
        self.assertFalse(cor.is_candidate(p))

    def test_gz_never_candidate(self):
        p = _write(self.root / "a.json.gz", b"x" * 2_000_000)
        self.assertFalse(cor.is_candidate(p))

    def test_binary_so_not_candidate(self):
        p = _write(self.root / "a.so", b"\x7fELF\x00\x01" + b"\x00" * 2_000_000)
        self.assertFalse(cor.is_candidate(p))

    def test_bak_text_is_candidate(self):
        p = _write(self.root / "events.json.bak", b'{"x": 1}' * 200000)
        self.assertTrue(cor.is_candidate(p))

    def test_bak_binary_not_candidate(self):
        p = _write(self.root / "x.bak", b"\x00\x01\x02" + b"\x00" * 2_000_000)
        self.assertFalse(cor.is_candidate(p))

    def test_unknown_suffix_text_sniff(self):
        p = _write(
            self.root / "report.html.stale-codes-backup",
            b"<html></html>" * 200000,
        )
        self.assertTrue(cor.is_candidate(p))

    def test_jsonl_is_candidate(self):
        p = _write(self.root / "outcomes.jsonl", b'{"a": 1}\n' * 200000)
        self.assertTrue(cor.is_candidate(p))

    def test_venv_skipped_even_if_text(self):
        p = _write(
            self.root / "d" / ".venv" / "lib" / "big.json",
            b'{"x": 1}' * 200000,
        )
        self.assertFalse(cor.is_candidate(p))

    def test_symlink_skipped(self):
        target = _write(self.root / "real.json", b'{"x": 1}' * 200000)
        link = self.root / "link.json"
        link.symlink_to(target)
        self.assertFalse(cor.is_candidate(link))


class TestEligibleFolders(unittest.TestCase):
    def test_cutoff_keeps_today_and_yesterday_raw(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            today = date(2026, 12, 6)
            for d in ["2026-12-04", "2026-12-05", "2026-12-06", "databases"]:
                (root / d).mkdir()
            got = [d.isoformat() for d, _ in cor.eligible_folders(root, today, 2)]
            self.assertEqual(got, ["2026-12-04"])

    def test_non_date_dirs_ignored(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "databases").mkdir()
            (root / "2026-12-01").mkdir()
            got = [d.isoformat() for d, _ in
                   cor.eligible_folders(root, date(2026, 12, 6), 2)]
            self.assertEqual(got, ["2026-12-01"])


class TestCompressRestore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.manifest = self.root / "manifest.jsonl"
        self.log = self.root / "log.txt"

    def tearDown(self):
        self.tmp.cleanup()

    def test_round_trip_and_manifest_entry(self):
        data = (b'{"eventId": "sr:match:1", "x": "y"}' * 50000)
        p = _write(self.root / "2026-12-03" / "events.json", data)
        ok, o, g, sha_o, sha_g = cor.compress_one(p, None)
        self.assertTrue(ok)
        self.assertEqual(o, len(data))
        self.assertEqual(sha_o, hashlib.sha256(data).hexdigest())
        self.assertFalse(p.exists())
        gz = self.root / "2026-12-03" / "events.json.gz"
        self.assertTrue(gz.exists())
        self.assertEqual(
            hashlib.sha256(gzip.decompress(gz.read_bytes())).hexdigest(),
            sha_o,
        )
        self.assertLess(g, o // 5)  # JSON compresses hard

    def test_restore_verified_against_manifest(self):
        data = b'{"a": 1}' * 200000
        p = _write(self.root / "2026-12-03" / "events.json", data)
        ok, o, g, sha_o, sha_g = cor.compress_one(p, None)
        self.assertTrue(ok)
        with open(self.manifest, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({
                "file": "2026-12-03/events.json",
                "original_bytes": o,
                "compressed_bytes": g,
                "sha256_original": sha_o,
                "sha256_compressed": sha_g,
            }) + "\n")
        gz = self.root / "2026-12-03" / "events.json.gz"
        self.assertEqual(cor.restore(gz, self.root, self.manifest, None), 0)
        self.assertEqual(p.read_bytes(), data)
        self.assertFalse(gz.exists())

    def test_restore_refuses_when_original_exists(self):
        p = _write(self.root / "2026-12-03" / "events.json", b"{}" * 300000)
        gz = self.root / "2026-12-03" / "events.json.gz"
        gz.write_bytes(gzip.compress(b"{}" * 300000))
        self.assertEqual(cor.restore(gz, self.root, self.manifest, None), 0)
        self.assertTrue(gz.exists())  # kept: original was already there


class TestMainDryRun(unittest.TestCase):
    def test_dry_run_never_touches_today_or_yesterday(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            today = date.today()
            for delta in (0, 1, 3):
                d = today - timedelta(days=delta)
                _write(
                    root / d.isoformat() / "events.json",
                    b'{"x": 1}' * 200000,
                )
                # old mtime so the 24h guard does not skip the old folder
                from datetime import datetime as _dt
                os.utime(
                    root / d.isoformat() / "events.json",
                    (0, _dt.combine(
                        today - timedelta(days=10), _dt.min.time()
                    ).timestamp()),
                )
            rc = cor.main([
                "--root", str(root),
                "--manifest", str(root / "m.jsonl"),
                "--log", str(root / "c.log"),
                "--dry-run",
            ])
            self.assertEqual(rc, 0)
            # only the 3-days-old file is listed as a candidate
            self.assertTrue((root / (today - timedelta(days=3)).isoformat()
                             / "events.json").exists())
            self.assertFalse((root / "m.jsonl").exists())


class TestSuiteFixtures(unittest.TestCase):
    """F-219: compression must never touch a regression-suite fixture."""

    def test_listed_fixtures_are_skipped_by_is_suite_fixture(self):
        self.assertTrue(cor.is_suite_fixture("2026-12-01/events.json"))
        self.assertTrue(cor.is_suite_fixture(
            "2026-12-02/builds/neural-engine/ne2-story-live/"
            "story_verdicts.json"))
        self.assertTrue(cor.is_suite_fixture(
            "2026-12-01/football_data/raw/2425/E0.csv"))
        self.assertTrue(cor.is_suite_fixture(
            "2026-12-03/regen_phase1_v2/enrichment_v2.json"))
        self.assertTrue(cor.is_suite_fixture(
            "2026-12-02/analysis_results/batch_6_candidates.json"))
        self.assertFalse(cor.is_suite_fixture("2026-12-05/verdicts.json"))
        self.assertFalse(cor.is_suite_fixture("2026-12-01/report.html"))
        self.assertFalse(cor.is_suite_fixture(
            "2026-12-02/builds-not-a-fixture/x.json"))

    def test_main_keeps_fixture_raw_and_compresses_the_rest(self):
        # A real main() run (not --dry-run) in a tmp root: the listed
        # fixture stays raw, a same-sized non-fixture file is gzipped.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            today = date.today()
            old = today - timedelta(days=3)
            fixture = _write(
                root / "2026-12-01" / "events.json",
                b'{"eventId": "sr:match:1"}' * 100000,
            )
            other = _write(
                root / old.isoformat() / "events.json",
                b'{"eventId": "sr:match:2"}' * 100000,
            )
            # Old mtimes so the 24h guard does not skip either file.
            from datetime import datetime as _dt
            for p in (fixture, other):
                os.utime(p, (0, _dt.combine(
                    today - timedelta(days=10), _dt.min.time()
                ).timestamp()))
            rc = cor.main([
                "--root", str(root),
                "--manifest", str(root / "m.jsonl"),
                "--log", str(root / "c.log"),
                "--keep-days", "2",
            ])
            self.assertEqual(rc, 0)
            self.assertTrue(fixture.exists())  # F-219: never compressed
            self.assertFalse(
                (root / "2026-12-01" / "events.json.gz").exists())
            self.assertFalse(other.exists())  # compressed away
            self.assertTrue(
                (root / old.isoformat() / "events.json.gz").exists())


class TestSuiteFixtureDriftGuard(unittest.TestCase):
    """F-219: compression and the suite must agree.

    Every run-folder file a test references must be covered by
    SUITE_FIXTURE_FILES / SUITE_FIXTURE_DIRS. If a test is added that
    reads a new run-folder file and the lists are not extended, this
    test fails and names the uncovered path.

    How it finds references (all three forms occur in tests/):
    (a) literal "daily-runs/YYYY-MM-DD/..." strings;
    (b) os.path.join(RUN_VAR, "name", ...) where RUN_VAR is bound to a
        daily-runs date in the same file;
    (c) os.path.join(..., "daily-runs", "YYYY-MM-DD", "name", ...).
    It also resolves tuple constants of filenames iterated into a
    mapped run var (REAL_FILES in test_item2_manifest.py). Joins built
    from a computed name (e.g. analysis_results/batch_N.json from a
    variable) are not resolvable and are covered by the directory
    prefixes instead; paths that do not exist on disk are skipped.
    """

    def test_every_suite_referenced_run_file_is_excluded(self):
        runs_root = Path.home() / "workspace" / "daily-runs"
        if not runs_root.is_dir():
            self.skipTest("no daily-runs root on this machine")
        tests_dir = Path(HERE)
        literal_re = re.compile(
            r"daily-runs/(20\d\d-\d\d-\d\d)/([A-Za-z0-9_./\-*]+)")
        vardef_re = re.compile(
            r"(\w+)\s*=\s*[^\n]{0,300}?(20\d\d-\d\d-\d\d)")
        join_re = re.compile(
            r"os\.path\.join\(\s*(\w+)\s*,((?:\s*\"[^\"]*\"\s*,?)+)\)")
        frag_re = re.compile(
            r"\"daily-runs\"\s*,\s*\"(20\d\d-\d\d-\d\d)\""
            r"((?:\s*,\s*\"[^\"]*\")*)")
        tuple_re = re.compile(
            r"(\w+)\s*=\s*\(((?:\s*\"[^\"]+\"\s*,?)+)\)")
        uncovered = []
        for path in sorted(tests_dir.rglob("*.py")):
            if "tmp" in path.parts or "__pycache__" in path.parts:
                continue
            if path.name == "test_compress_old_runs.py":
                continue
            text = path.read_text(encoding="utf-8")
            refs = []  # (date, rest) pairs referenced by this file
            for m in literal_re.finditer(text):
                rest = m.group(2).rstrip(".,)]}'\"")
                if rest:
                    refs.append((m.group(1), rest))
            var_dates = {}
            # Single-line only: the date must be on the same line as the
            # assignment. A cross-line span wrongly maps STAGE (the repo
            # files/ dir, bound from __file__) to the date of the RUN
            # literal on the following line, which would flag repo files
            # (STAGE/slips_config.json, STAGE/build_report.py, ...) as
            # run-folder fixtures.
            for m in vardef_re.finditer(text):
                if "daily-runs" in m.group(0):
                    var_dates[m.group(1)] = m.group(2)
            for m in join_re.finditer(text):
                var, args = m.group(1), m.group(2)
                if var not in var_dates:
                    continue
                names = re.findall(r"\"([^\"]*)\"", args)
                if names:
                    refs.append((var_dates[var], "/".join(names)))
            for m in frag_re.finditer(text):
                names = re.findall(r"\"([^\"]*)\"", m.group(2))
                if names:
                    refs.append((m.group(1), "/".join(names)))
            tuple_defs = {}
            for m in tuple_re.finditer(text):
                tuple_defs[m.group(1)] = re.findall(
                    r"\"([^\"]+)\"", m.group(2))
            for m in re.finditer(r"for\s+(\w+)\s+in\s+(\w+)\s*:", text):
                loopvar, tup = m.group(1), m.group(2)
                if tup not in tuple_defs:
                    continue
                join_loop = re.compile(
                    r"os\.path\.join\(\s*(\w+)\s*,\s*"
                    + re.escape(loopvar) + r"\s*\)")
                for jm in join_loop.finditer(text):
                    if jm.group(1) in var_dates:
                        for name in tuple_defs[tup]:
                            refs.append((var_dates[jm.group(1)], name))
            for datestr, rest in refs:
                if "*" in rest:
                    # A glob: protect the directory the glob reads.
                    parent = rest.split("*")[0].rstrip("/")
                    rel = "%s/%s/" % (datestr, parent)
                    target = runs_root / datestr / parent
                else:
                    rel = "%s/%s" % (datestr, rest)
                    target = runs_root / datestr / rest
                if not target.exists():
                    continue
                if target.is_dir() and not rel.endswith("/"):
                    rel = rel + "/"
                if not cor.is_suite_fixture(rel):
                    uncovered.append("%s (from %s)" % (rel, path.name))
        self.assertEqual(
            uncovered, [],
            "run-folder files the suite reads but compression would "
            "delete -- add them to SUITE_FIXTURE_FILES/_DIRS:\n"
            + "\n".join(uncovered),
        )


if __name__ == "__main__":
    unittest.main()
