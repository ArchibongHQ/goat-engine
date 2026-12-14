#!/usr/bin/env python3
"""Regression tests for the football-data refresh fixes
(files/football_data_refresh.py + the --force-download threading in
files/football_data_loader.py).

  (a) division-aware mapping: a normalised name matching two
      Sportradar teams is resolved by division, never guessed;
  (b) the 16 failing divisions are out-of-season (404), not stale
      and not failed;
  (c) --force-download guarantee: a forced re-download never makes
      the data worse.

No live calls: downloads are mocked; the loader test uses a stub
refresh.py in a temp dir. Run (from files/):
  python3 tests/test_football_data_refresh.py
or:  python3 -m unittest tests.test_football_data_refresh
"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import football_data_loader as fdl
import football_data_refresh as rfr


def _fake_csv(latest_ddmmyyyy, rows=40):
    """A minimal parseable football-data CSV, >1000 bytes, whose
    latest Date is ``latest_ddmmyyyy`` (DD/MM/YYYY)."""
    header = "Div,Date,Time,HomeTeam,AwayTeam,FTR,HTHG,HTAG,FTHG,FTAG\n"
    line = ("E0,%s,15:00,Arsenal,Chelsea,H,1,0,2,1\n"
            % latest_ddmmyyyy)
    return (header + line * rows).encode("utf-8")


def _read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def _read_text(path):
    with open(path) as f:
        return f.read()


class _FakeResponse:
    def __init__(self, data):
        self._data = data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self._data


class TestOutOfSeason(unittest.TestCase):
    def test_sixteen_failing_divisions_are_out_of_season(self):
        expected = {"ARG", "AUT", "BRA", "CHN", "DEN", "FIN", "IRL",
                    "JAP", "MEX", "NOR", "POL", "ROM", "RUS", "SUI",
                    "SWE", "USA"}
        self.assertEqual(set(rfr.OUT_OF_SEASON), expected)
        self.assertEqual(len(rfr.DIVISIONS), 22)
        self.assertIn("EC", rfr.DIVISIONS)  # downloads fine, stays active
        self.assertFalse(set(rfr.OUT_OF_SEASON) & set(rfr.DIVISIONS))
        self.assertEqual(set(rfr.DIVISIONS) | set(rfr.OUT_OF_SEASON),
                         set(rfr.DIVISION_LABELS))

    def test_division_for_event_message_counts_active_divisions(self):
        ev = {"league": "Nowhere League",
              "stats": {"match_info": [{"data": {"match": {"teams": {
                  "home": {"countrycode": {"name": "England"}}}}}}]}}
        div, reason = rfr.division_for_event(ev)
        self.assertIsNone(div)
        self.assertIn("22 divisions", reason)


class TestDivisionAwareMapping(unittest.TestCase):
    def test_division_disambiguates_same_name_two_divisions(self):
        # "Betis" and "Real Betis" normalise to the same name; the
        # football-data side is the Spanish club (SP1), and only one
        # Sportradar candidate plays in SP1.
        mapping, unmapped_fd, unmapped_sr, ambiguous, disamb = \
            rfr.build_mapping(
                {"Real Betis"}, {"Betis", "Real Betis"},
                {"Real Betis": {"SP1"}},
                {"Betis": {"E0"}, "Real Betis": {"SP1"}})
        self.assertEqual(mapping, {"Real Betis": "Real Betis"})
        self.assertEqual(unmapped_fd, [])
        self.assertEqual(ambiguous, [])
        self.assertEqual(len(disamb), 1)
        self.assertEqual(disamb[0]["sportradar"], "Real Betis")
        self.assertEqual(disamb[0]["division"], ["SP1"])

    def test_still_ambiguous_when_division_does_not_resolve(self):
        # Neither candidate plays in the football-data team's division.
        mapping, _u_fd, _u_sr, ambiguous, disamb = rfr.build_mapping(
            {"Real Betis"}, {"Betis", "Real Betis"},
            {"Real Betis": {"SP1"}},
            {"Betis": {"E0"}, "Real Betis": {"E0"}})
        self.assertEqual(mapping, {})
        self.assertEqual(len(ambiguous), 1)
        self.assertEqual(ambiguous[0]["candidates"],
                         ["Betis", "Real Betis"])
        self.assertEqual(disamb, [])

    def test_unique_match_never_refused_for_division_mismatch(self):
        # Division is only a tie-breaker: a unique match maps even
        # when the day's events put the team in another division
        # (cup fixtures).
        mapping, _u_fd, _u_sr, ambiguous, disamb = rfr.build_mapping(
            {"Arsenal"}, {"Arsenal"},
            {"Arsenal": {"SP1"}}, {"Arsenal": {"E0"}})
        self.assertEqual(mapping, {"Arsenal": "Arsenal"})
        self.assertEqual(ambiguous, [])
        self.assertEqual(disamb, [])

    def test_no_division_info_behaves_as_before(self):
        mapping, _u_fd, _u_sr, ambiguous, disamb = rfr.build_mapping(
            {"Real Betis"}, {"Betis", "Real Betis"})
        self.assertEqual(mapping, {})
        self.assertEqual(len(ambiguous), 1)
        self.assertEqual(disamb, [])


class TestForceDownload(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.raw = os.path.join(self.tmp.name, "raw", "2627")
        os.makedirs(self.raw)
        self.path = os.path.join(self.raw, "E0.csv")
        with open(self.path, "wb") as f:
            f.write(_fake_csv("10/12/2026"))
        self.old_bytes = _read_bytes(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_older_server_data_keeps_old_file(self):
        with mock.patch("urllib.request.urlopen",
                        return_value=_FakeResponse(
                            _fake_csv("09/12/2026"))):
            _p, status = rfr.download_division(
                "2627", "E0", self.raw, force=True)
        self.assertTrue(status.startswith("force_failed"), status)
        self.assertEqual(_read_bytes(self.path), self.old_bytes)

    def test_bad_payload_keeps_old_file(self):
        with mock.patch("urllib.request.urlopen",
                        return_value=_FakeResponse(b"not a csv at all")):
            _p, status = rfr.download_division(
                "2627", "E0", self.raw, force=True)
        self.assertTrue(status.startswith("force_failed"), status)
        self.assertEqual(_read_bytes(self.path), self.old_bytes)

    def test_newer_server_data_replaces(self):
        new_bytes = _fake_csv("11/12/2026")
        with mock.patch("urllib.request.urlopen",
                        return_value=_FakeResponse(new_bytes)):
            _p, status = rfr.download_division(
                "2627", "E0", self.raw, force=True)
        self.assertEqual(status, "downloaded")
        self.assertEqual(_read_bytes(self.path), new_bytes)

    def test_cache_is_used_without_force_and_bypassed_with_it(self):
        with mock.patch("urllib.request.urlopen") as fake_open:
            _p, status = rfr.download_division(
                "2627", "E0", self.raw, force=False)
        self.assertEqual(status, "cached")
        fake_open.assert_not_called()
        with mock.patch("urllib.request.urlopen",
                        return_value=_FakeResponse(
                            _fake_csv("11/12/2026"))) as fake_open:
            _p, status = rfr.download_division(
                "2627", "E0", self.raw, force=True)
        self.assertEqual(status, "downloaded")
        fake_open.assert_called_once()


_STUB_REFRESH = '''\
import json, os, sys
out = sys.argv[sys.argv.index("--out") + 1]
run_date = sys.argv[sys.argv.index("--date") + 1]
with open(os.path.join(out, "argv.log"), "w") as f:
    f.write(" ".join(sys.argv))
json.dump({"generated_at": "x", "run_date": run_date, "fixtures": 0,
           "covered": 0, "blocks": []},
          open(os.path.join(out, "dryrun_%s.json" % run_date), "w"))
for name in ("coverage.json", "derived.json", "parsed.json"):
    json.dump({}, open(os.path.join(out, name), "w"))
'''


class TestLoaderForceFlag(unittest.TestCase):
    def _run(self, force):
        tmp = tempfile.TemporaryDirectory()
        run_dir = tmp.name
        fd_dir = os.path.join(run_dir, "football_data")
        os.makedirs(fd_dir)
        with open(os.path.join(fd_dir, "refresh.py"), "w") as f:
            f.write(_STUB_REFRESH)
        with open(os.path.join(run_dir, "events.json"), "w") as f:
            json.dump([], f)
        result = fdl.run_refresh(
            "2026-12-10", run_dir, fd_dir=fd_dir, force_download=force,
            refresh_py=os.path.join(fd_dir, "refresh.py"))
        argv = _read_text(os.path.join(fd_dir, "argv.log"))
        tmp.cleanup()
        return result, argv

    def test_loader_passes_force_download_when_asked(self):
        result, argv = self._run(True)
        self.assertEqual(result["status"], "ok")
        self.assertIn("--force-download", argv.split())

    def test_loader_omits_force_download_by_default(self):
        result, argv = self._run(False)
        self.assertEqual(result["status"], "ok")
        self.assertNotIn("--force-download", argv.split())


class TestRefreshResolution(unittest.TestCase):
    """Loader must run the live-synced beside-loader refresh, not the
    chain-copied run-folder refresh.py that went stale (14 Dec 2026:
    merged mapping fixes never ran live)."""

    def test_beside_loader_copy_wins_over_run_folder(self):
        with tempfile.TemporaryDirectory() as root:
            beside = os.path.join(root, "engine")
            fd_dir = os.path.join(root, "run", "football_data")
            os.makedirs(beside)
            os.makedirs(fd_dir)
            with open(os.path.join(beside, "football_data_refresh.py"),
                      "w") as f:
                f.write("# engine copy\n")
            with open(os.path.join(fd_dir, "refresh.py"), "w") as f:
                f.write("# stale chain copy\n")
            self.assertEqual(
                fdl.resolve_refresh_py(fd_dir, beside_dir=beside),
                os.path.join(beside, "football_data_refresh.py"))

    def test_fallback_and_explicit_pin(self):
        with tempfile.TemporaryDirectory() as root:
            fd_dir = os.path.join(root, "football_data")
            os.makedirs(fd_dir)
            self.assertEqual(
                fdl.resolve_refresh_py(fd_dir, beside_dir=root),
                os.path.join(fd_dir, "refresh.py"))
            self.assertEqual(
                fdl.resolve_refresh_py(fd_dir, refresh_py="/x/y.py",
                                       beside_dir=root),
                "/x/y.py")


if __name__ == "__main__":
    unittest.main()
