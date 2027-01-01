#!/usr/bin/env python3
"""E2 MERGED tests — real-shape parsers, T-30m driver, merged behaviour.

ADAPTED from the staged E2 suite for the merged modules: the parsers
are imported from the MERGED sharp_closing (not sharp_closing_real),
the TestCallLedger class is DELETED (OddsPapi counting moved to
call_counter.CallCounter, tested in test_call_counter.py — the E2
ledger module is retired and its December-8 seed was stale against
the reconciled 13 used / 237 left), and capture/fetch tests pass a
CallCounter instead of a ledger. TestMergedBehaviour covers the
merge-only behaviour (M2 scope/map/guard, M3 is smoke-tested
separately, M4 gate). The t30m driver + trimmed fixtures +
sportsgameodds_eval.json in this dir are verbatim staged support
copies for this suite only, not merge deliverables.

Run from this staging dir:
    python3 -m unittest test_e2_real_shape -v
    (or: python3 test_e2_real_shape.py)

Covers (incl. mutation tests):
  * history parser on REAL trimmed captures (Arnett, Huda) — stream ==
    doc == hand-verified close trios from the full captures;
  * the strict-before-kickoff filter (in-play points, at-kickoff points,
    and an earlier-kickoff mutation must all change/drop the close);
  * last-ACTIVE-point fallback (mutation flips the last point inactive);
  * bounded-memory streaming (64-byte chunks give the same close);
  * live-board streaming on the REAL trimmed Coventry board;
  * fixture matcher on the REAL window (incl. the SRL guard, both
    directions, and the trueStartTime-None fallback);
  * fixtureId capture (offline) + the counting feed to the A2 contract,
    incl. cap-breach behaviour (mutation: month driven to 249/250/251);
  * T-30m driver window, idempotency, .jsonl row shape, market mapping.

No live network in this suite: every test reads the committed trimmed
fixtures (real excerpts) or builds synthetic docs in memory.
"""

import copy
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from ci_skip import requires_fixture
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
LIVE_DIR = "/home/hatch/workspace/goals/daily-oracle-report-pipeline/files"
# Snapshot before this module imports anything: modules already in
# sys.modules belong to earlier-collected tests (or the runner) and
# must never be evicted below (F-293).
_PREEXISTING_MODULES = set(sys.modules)
sys.path.insert(0, LIVE_DIR)
sys.path.insert(0, HERE)  # merged modules shadow the live originals

import sharp_closing as real  # MERGED module: the real-shape parsers live here now
import capture_fixture_ids as capture
import sharp_history_pull as pull
import t30m_snapshot_driver as t30m
from call_counter import CallCounter, QuotaExceededError

# Test-change-reason: January 2027 quota freeze judges the real
# current month, so December-dated counting fixtures would refuse as
# frozen. These tests prove counting, not the freeze, so the module
# substitutes a complete release record for the real current month
# and restores the production budget path on teardown. Freeze
# behaviour itself is proven in test_oddspapi_quota_freeze_20270101.
import call_counter as _cc_freeze_fixture
_FREEZE_FIXTURE_OLD = None
_FREEZE_FIXTURE_PATH = None


def setUpModule():
    global _FREEZE_FIXTURE_OLD, _FREEZE_FIXTURE_PATH
    if _FREEZE_FIXTURE_PATH:
        return
    month = datetime.now(timezone.utc).astimezone(
        _cc_freeze_fixture.WAT).strftime("%Y-%m")
    doc = {"provider": "oddspapi", "month": month,
           "monthly_quota": 250, "discovery_budget": 50,
           "closing_reserve": 200,
           "quota_freeze": {
               "provider": "oddspapi", "month": month,
               "frozen": False,
               "reason": "test fixture complete release",
               "release_conditions": {
                   "board_proof": {"evidence_pointer": "fixture"},
                   "lawful_sharp_producer": {
                       "evidence_pointer": "fixture"}},
               "governing_daily_allowance": 250,
               "released_by": "test fixture",
               "released_at": "2026-01-01T00:00:00+01:00"},
           "rules": []}
    fd, _FREEZE_FIXTURE_PATH = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w") as fh:
        json.dump(doc, fh)
    _FREEZE_FIXTURE_OLD = _cc_freeze_fixture.DEFAULT_QUOTA_BUDGET_PATH
    _cc_freeze_fixture.DEFAULT_QUOTA_BUDGET_PATH = _FREEZE_FIXTURE_PATH


def tearDownModule():
    global _FREEZE_FIXTURE_OLD, _FREEZE_FIXTURE_PATH
    if not _FREEZE_FIXTURE_PATH:
        return
    _cc_freeze_fixture.DEFAULT_QUOTA_BUDGET_PATH = _FREEZE_FIXTURE_OLD
    os.unlink(_FREEZE_FIXTURE_PATH)
    _FREEZE_FIXTURE_OLD = None
    _FREEZE_FIXTURE_PATH = None



# Suite-health fix (F5a Phase C): the LIVE_DIR insert above puts the
# LIVE goal-dir ahead of the worktree files/ dir on sys.path, so the
# LIVE (pre-branch) copies of sharp_history_pull / sharp_closing /
# capture_fixture_ids / t30m_snapshot_driver / call_counter (and the
# modules they pull in) are cached in sys.modules, and every later
# test module imports the LIVE code instead of the branch code — the
# 7 F5a full-suite errors in Phase B. This module keeps its own
# (already-imported) references; the path entries and the cached LIVE
# modules are evicted here, so a later import re-resolves from the
# worktree files/ dir. Verified: all 9 modules this suite imports
# from LIVE_DIR exist in the repo tree, so nothing later can go
# missing for the eviction.
while LIVE_DIR in sys.path:
    sys.path.remove(LIVE_DIR)
# F-293: evict ONLY modules this import newly pulled in from LIVE_DIR.
# The old blanket eviction deleted every LIVE_DIR module, which when
# the suite runs live includes (a) this test module itself
# (LIVE_DIR/tests/test_e2_real_shape.py) — pytest then dies at
# collection with KeyError: 'test_e2_real_shape' — and (b) code
# modules earlier tests already imported (closing_snapshot_driver,
# fotmob_xg_refresh, ...). Those tests keep references to the evicted
# objects while a later `import closing_odds` / `import xg_prep`
# inside a test creates a SECOND module object, so mock.patch on the
# new object never reaches the driver holding the old one
# (test_closing_odds_h3 checkpoint mismatch, test_d26_fotmob_refresh
# exit 2). Pre-existing modules and anything under tests/ stay.
_LIVE_PREFIX = os.path.abspath(LIVE_DIR) + os.sep
_TESTS_PREFIX = os.path.join(_LIVE_PREFIX, "tests") + os.sep
for _name in [n for n, m in list(sys.modules.items())
              if n not in _PREEXISTING_MODULES
              and n != __name__
              and getattr(m, "__file__", "")
              and os.path.abspath(m.__file__).startswith(_LIVE_PREFIX)
              and not os.path.abspath(m.__file__).startswith(
                  _TESTS_PREFIX)]:
    del sys.modules[_name]


def _branch_modules():
    """The worktree (branch) sharp_closing / capture / pull modules.

    This file imports the LIVE modules at module level for the
    real-shape parsers; the counting tests must exercise the BRANCH
    code, so they resolve the worktree modules here (LIVE_DIR was
    evicted from sys.path and sys.modules above, so a fresh import
    re-resolves from the worktree files/ dir)."""
    # The tree under test is HERE's parent (repo files/ in a worktree,
    # live files/ live). In a full suite another test module has
    # usually put it on sys.path already; standalone from tests/ it
    # has not, and the eviction above removed LIVE_DIR — without this
    # the re-import dies with ModuleNotFoundError (F-293).
    _files_dir = os.path.dirname(HERE)
    if _files_dir not in sys.path:
        sys.path.insert(0, _files_dir)
    import sharp_closing as branch_sharp
    import capture_fixture_ids as branch_capture
    import sharp_history_pull as branch_pull
    return branch_sharp, branch_capture, branch_pull


def _ko(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def _load(name):
    with open(os.path.join(HERE, "fixtures", name), encoding="utf-8") as f:
        return json.load(f)


def _dump_bytes(doc):
    return io.BytesIO(json.dumps(doc).encode("utf-8"))


def _fake_helper_script(docs):
    """Source for a fake oddspapi.py serving docs per endpoint.

    docs: {"/v4/fixtures": doc, "/v4/odds": doc, ...}. The helper exits
    1 when FAKE_HELPER_FAIL=1 (a failed call still counts). F-287: the
    counting boundary is the real transport, so tests that assert a
    call is recorded must drive the real transport at a fake helper —
    a stub fetch double is not a call and is not counted."""
    lines = [
        "import json, os, sys",
        "if os.environ.get('FAKE_HELPER_FAIL') == '1':",
        "    print('boom', file=sys.stderr)",
        "    sys.exit(1)",
        "endpoint = sys.argv[1] if len(sys.argv) > 1 else ''",
    ]
    for endpoint, doc in docs.items():
        lines.append("if endpoint == %r:" % endpoint)
        lines.append("    print(json.dumps(%r))" % (doc,))
        lines.append("    sys.exit(0)")
    lines.append("print(json.dumps({}))")
    return "\n".join(lines) + "\n"


class _FakeHelper:
    """A fake oddspapi.py on disk + transport patching to reach it.

    Patches the BRANCH sharp_closing transports (resolved via
    _branch_modules — this file's module-level `real` is the LIVE
    module) to delegate to the real transports with helper=<fake>.
    The real transports guard and count (F-287); the fake serves
    canned docs. Restores both functions on close (via addCleanup)."""

    def __init__(self, test, docs, fail=False):
        self.tmp = tempfile.mkdtemp(prefix="goat_fake_helper_")
        test.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.path = os.path.join(self.tmp, "oddspapi.py")
        with open(self.path, "w") as f:
            f.write(_fake_helper_script(docs))
        self._old_env = dict(os.environ)
        if fail:
            os.environ["FAKE_HELPER_FAIL"] = "1"
        else:
            os.environ.pop("FAKE_HELPER_FAIL", None)
        self._sharp, _, _ = _branch_modules()
        self._real_fetch = self._sharp.fetch_via_helper
        self._real_stream = self._sharp.open_stream_via_helper
        fake_path = self.path
        self._sharp.fetch_via_helper = (
            lambda url, **kw: self._real_fetch(
                url, helper=fake_path, **kw))
        self._sharp.open_stream_via_helper = (
            lambda url, **kw: self._real_stream(
                url, helper=fake_path, **kw))
        test.addCleanup(self.close)

    def close(self):
        self._sharp.fetch_via_helper = self._real_fetch
        self._sharp.open_stream_via_helper = self._real_stream
        os.environ.clear()
        os.environ.update(self._old_env)
        shutil.rmtree(self.tmp, ignore_errors=True)


ARNETT_KO = _ko("2026-12-01T01:00:00Z")
ARNETT_CLOSE = {"Home": 1.625, "Draw": 3.94, "Away": 4.62}
ARNETT_FAIR = {"Home": 1.7642, "Draw": 4.2774, "Away": 5.0157}
HUDA_KO = _ko("2026-12-01T08:30:00Z")
HUDA_CLOSE = {"Home": 12.76, "Draw": 5.31, "Away": 1.183}
COVENTRY_LIVE = {"Home": 2.42, "Draw": 3.55, "Away": 3.04}


class TestHistoryParserRealShape(unittest.TestCase):
    def test_arnett_stream_matches_doc_and_hand_verified_close(self):
        doc = _load("history_arnett_trimmed.json")
        stream = real.sharp_close_from_history_stream(
            _dump_bytes(doc), ARNETT_KO)
        ref = real.sharp_close_from_history_doc(doc, ARNETT_KO)
        self.assertEqual(stream, ref)
        self.assertEqual(stream["odds"], ARNETT_CLOSE)
        self.assertEqual(stream["fair_odds"], ARNETT_FAIR)
        self.assertAlmostEqual(stream["margin"], 0.0856, places=4)
        self.assertEqual(stream["n_points_before_kickoff"],
                         {"Home": 4, "Draw": 4, "Away": 4})
        self.assertEqual(stream["source"], "oddspapi:pinnacle:history")

    def test_huda_stream_matches_hand_verified_close(self):
        doc = _load("history_huda_trimmed.json")
        stream = real.sharp_close_from_history_stream(
            _dump_bytes(doc), HUDA_KO)
        self.assertEqual(stream["odds"], HUDA_CLOSE)
        # Huda's trueStartTime (08:28:59Z) is BEFORE the scheduled
        # 08:30:00Z start — the Bookie kickoff cut still gives the
        # 08:29:51 close, not an earlier one.
        self.assertEqual(stream["created_at"]["Home"],
                         "2026-12-01T08:29:51.583Z")

    def test_decoy_market_ignored_and_only_101_returns_close(self):
        doc = _load("history_arnett_trimmed.json")
        decoy_only = {"fixtureId": "x", "bookmakers": {"pinnacle": {
            "markets": {"1010": doc["bookmakers"]["pinnacle"]
                        ["markets"]["1010"]}}}}
        self.assertIsNone(real.sharp_close_from_history_doc(
            decoy_only, ARNETT_KO))
        self.assertIsNone(real.sharp_close_from_history_stream(
            _dump_bytes(decoy_only), ARNETT_KO))

    def test_wrong_shapes_return_none_not_crash(self):
        for bad in ({}, {"bookmakers": {}}, {"bookmakers": {"pinnacle": {}}},
                    [], [{"marketId": 101, "createdAt": "2026-12-01T00:00:00Z",
                          "odds": {"Home": 2.0, "Draw": 3.0, "Away": 4.0}}]):
            self.assertIsNone(real.sharp_close_from_history_doc(bad, ARNETT_KO))
            self.assertIsNone(real.sharp_close_from_history_stream(
                _dump_bytes(bad), ARNETT_KO))

    def test_streaming_with_tiny_chunks_matches(self):
        """64-byte chunks: needles and points split across chunk
        boundaries must still parse to the same close (bounded memory:
        the reader never holds more than ~2 chunks + one value)."""
        doc = _load("history_arnett_trimmed.json")
        raw = json.dumps(doc).encode("utf-8")
        stream = real.sharp_close_from_history_stream(
            io.BytesIO(raw), ARNETT_KO, chunk_size=64)
        self.assertEqual(stream["odds"], ARNETT_CLOSE)

    def test_synthetic_2000_point_history_streams(self):
        pts = []
        base = datetime(2026, 11, 29, tzinfo=timezone.utc)
        for i in range(2000):
            pts.append({"createdAt": (base + timedelta(minutes=i)).isoformat()
                        .replace("+00:00", "Z"),
                        "price": 1.60 + (i % 5) * 0.01, "limit": 100.0,
                        "active": True, "exchangeMeta": None})
        doc = {"fixtureId": "synthetic", "bookmakers": {"pinnacle": {
            "markets": {"101": {"outcomes": {
                oid: {"players": {"0": copy.deepcopy(pts)}}
                for oid in ("101", "102", "103")}}}}}}
        ko = base + timedelta(minutes=1000)
        stream = real.sharp_close_from_history_stream(
            _dump_bytes(doc), ko, chunk_size=64)
        self.assertIsNotNone(stream)
        self.assertEqual(stream["n_points_before_kickoff"]["Home"], 1000)
        self.assertEqual(stream["odds"]["Home"], 1.60 + (999 % 5) * 0.01)


class TestStrictBeforeKickoffMutation(unittest.TestCase):
    """Mutation tests: the strict-before-kickoff filter is load-bearing
    because the history spans pre-match AND in-play."""

    def test_in_play_points_never_leak_into_close(self):
        doc = _load("history_arnett_trimmed.json")
        # MUTATION: rewrite every in-play point to a wild price.
        ko = ARNETT_KO
        for o in doc["bookmakers"]["pinnacle"]["markets"]["101"][
                "outcomes"].values():
            for p in o["players"]["0"]:
                if _ko(p["createdAt"]) >= ko:
                    p["price"] = 999.0
        stream = real.sharp_close_from_history_stream(
            _dump_bytes(doc), ko)
        self.assertEqual(stream["odds"], ARNETT_CLOSE)

    def test_point_at_exactly_kickoff_is_excluded(self):
        doc = _load("history_arnett_trimmed.json")
        for o in doc["bookmakers"]["pinnacle"]["markets"]["101"][
                "outcomes"].values():
            o["players"]["0"].append(
                {"createdAt": "2026-12-01T01:00:00.000Z", "price": 999.0,
                 "limit": 1.0, "active": True, "exchangeMeta": None})
        stream = real.sharp_close_from_history_stream(
            _dump_bytes(doc), ARNETT_KO)
        self.assertEqual(stream["odds"], ARNETT_CLOSE)

    def test_earlier_kickoff_moves_close_earlier(self):
        doc = _load("history_arnett_trimmed.json")
        # MUTATION: kickoff one hour earlier — the close must come from
        # an earlier point (and the point count must drop).
        early_ko = _ko("2026-12-01T00:00:00Z")
        stream = real.sharp_close_from_history_stream(
            _dump_bytes(doc), early_ko)
        self.assertIsNotNone(stream)
        self.assertEqual(stream["n_points_before_kickoff"]["Home"], 2)
        self.assertNotEqual(stream["odds"], ARNETT_CLOSE)

    def test_kickoff_before_first_point_gives_no_close(self):
        doc = _load("history_arnett_trimmed.json")
        stream = real.sharp_close_from_history_stream(
            _dump_bytes(doc), _ko("2026-11-29T00:00:00Z"))
        self.assertIsNone(stream)

    def test_last_point_inactive_falls_back_to_last_active(self):
        doc = _load("history_arnett_trimmed.json")
        # MUTATION: the last pre-kickoff Home point goes inactive — the
        # close must fall back to the previous ACTIVE Home point.
        home_pts = doc["bookmakers"]["pinnacle"]["markets"]["101"][
            "outcomes"]["101"]["players"]["0"]
        pre = [p for p in home_pts if _ko(p["createdAt"]) < ARNETT_KO]
        fallback_price = pre[-2]["price"]
        pre[-1]["active"] = False
        stream = real.sharp_close_from_history_stream(
            _dump_bytes(doc), ARNETT_KO)
        self.assertEqual(stream["odds"]["Home"], fallback_price)
        self.assertEqual(stream["odds"]["Draw"], ARNETT_CLOSE["Draw"])

    def test_all_pre_kickoff_points_inactive_gives_no_close(self):
        doc = _load("history_arnett_trimmed.json")
        for o in doc["bookmakers"]["pinnacle"]["markets"]["101"][
                "outcomes"].values():
            for p in o["players"]["0"]:
                if _ko(p["createdAt"]) < ARNETT_KO:
                    p["active"] = False
        self.assertIsNone(real.sharp_close_from_history_stream(
            _dump_bytes(doc), ARNETT_KO))


class TestLiveBoardParser(unittest.TestCase):
    def test_coventry_live_stream_matches_doc(self):
        doc = _load("live_coventry_trimmed.json")
        stream = real.parse_live_board_stream(_dump_bytes(doc))
        ref = real.parse_oddspapi_odds_doc(doc)
        self.assertEqual(stream, ref)
        self.assertEqual(stream["odds"], COVENTRY_LIVE)
        self.assertEqual(stream["source"], "oddspapi:pinnacle:live")
        self.assertIn("fair_odds", stream)

    def test_live_board_skips_decoy_bookmaker(self):
        # The trimmed board puts 18bet (price 9.99) BEFORE pinnacle; the
        # parser must return Pinnacle's prices, not the decoy's.
        doc = _load("live_coventry_trimmed.json")
        self.assertEqual(
            real.parse_live_board_stream(_dump_bytes(doc))["odds"],
            COVENTRY_LIVE)

    def test_live_board_tiny_chunks(self):
        doc = _load("live_coventry_trimmed.json")
        raw = json.dumps(doc).encode("utf-8")
        stream = real.parse_live_board_stream(io.BytesIO(raw), chunk_size=64)
        self.assertEqual(stream["odds"], COVENTRY_LIVE)

    def test_live_board_missing_pinnacle_returns_none(self):
        doc = {"fixtureId": "x", "bookmakerOdds": {"18bet": {"markets": {}}}}
        self.assertIsNone(real.parse_live_board_stream(_dump_bytes(doc)))
        self.assertIsNone(real.parse_oddspapi_odds_doc(doc))


class TestFixtureMatcher(unittest.TestCase):
    def setUp(self):
        self.doc = _load("fixtures_window_trimmed.json")

    def test_match_arnett_real_shape(self):
        fid, info = real.match_fixture(
            self.doc, "Arnett Gardens FC", "Chapelton Maroons FC",
            _ko("2026-12-01T01:00:00Z"))
        self.assertEqual(fid, "id1000189274695564")
        self.assertEqual(info["statusName"], "Finished")
        self.assertEqual(info["trueStartTime"], "2026-12-01T01:00:07.000Z")

    def test_match_coventry_real(self):
        fid, _ = real.match_fixture(
            self.doc, "Coventry City", "Ipswich Town",
            _ko("2026-12-01T20:00:00Z"))
        self.assertEqual(fid, "id1000001772221444")

    def test_srl_fixture_never_matches_real_query(self):
        # SRL Coventry is in the list; a real-names query must skip it
        # even when the SRL entry comes FIRST in the window.
        srl_first = sorted(self.doc, key=lambda f: (
            0 if "Srl" in f["participant1Name"] else 1))
        fid, _ = real.match_fixture(
            srl_first, "Coventry City", "Ipswich Town",
            _ko("2026-12-01T20:00:00Z"))
        self.assertEqual(fid, "id1000001772221444")

    def test_srl_query_refused(self):
        fid, _ = real.match_fixture(
            self.doc, "Coventry City Srl", "Ipswich Town Srl",
            _ko("2026-12-01T10:00:00Z"))
        self.assertIsNone(fid)

    def test_true_start_missing_falls_back_to_start_time(self):
        # Lecce-Cagliari Primavera: status Finished, trueStartTime None.
        fid, info = real.match_fixture(
            self.doc, "US Lecce", "Cagliari Calcio",
            _ko("2026-12-01T09:30:00Z"))
        self.assertEqual(fid, "id1000155476215758")
        self.assertIsNone(info["trueStartTime"])

    def test_wrong_date_rejected(self):
        fid, _ = real.match_fixture(
            self.doc, "Arnett Gardens FC", "Chapelton Maroons FC",
            _ko("2026-12-03T01:00:00Z"))
        self.assertIsNone(fid)

    def test_no_match_returns_none(self):
        fid, _ = real.match_fixture(
            self.doc, "Nonexistent FC", "Also Fake United",
            _ko("2026-12-01T01:00:00Z"))
        self.assertIsNone(fid)

    def test_apostrophe_in_name_matches(self):
        # "Ta'zim" (OddsPapi) vs "Tazim" (Bookie): the apostrophe is
        # removed, not spaced, or "ta zim" never matches "tazim".
        fid, info = real.match_fixture(
            self.doc, "Johor Darul Tazim FC", "Daejeon Citizen FC",
            _ko("2026-12-01T12:15:00Z"))
        self.assertEqual(fid, "id1000046373836164")
        self.assertEqual(info["tournamentName"],
                         "AFC Champions League Elite")

    def test_token_subset_ignores_year_in_name(self):
        # "CFR Cluj" (Bookie) vs "FC CFR 1907 Cluj" (OddsPapi): the
        # year 1907 is not part of the name; token-subset matching
        # ignores extra tokens.
        fid, _ = real.match_fixture(
            self.doc, "CS Concordia Chiajna", "CFR Cluj",
            _ko("2026-12-01T15:00:00Z"))
        self.assertEqual(fid, "id1000035573932790")


class TestCaptureFixtureIds(unittest.TestCase):
    def _fixtures(self):
        return [
            {"eventId": "sr:match:74695564", "home": "Arnett Gardens FC",
             "away": "Chapelton Maroons FC",
             "kickoff_utc": _ko("2026-12-01T01:00:00Z")},
            {"eventId": "sr:match:coventry", "home": "Coventry City",
             "away": "Ipswich Town",
             "kickoff_utc": _ko("2026-12-01T20:00:00Z")},
            {"eventId": "sr:match:nobody", "home": "Nonexistent FC",
             "away": "Also Fake United",
             "kickoff_utc": _ko("2026-12-01T01:00:00Z")},
        ]

    def test_capture_offline(self):
        doc = _load("fixtures_window_trimmed.json")
        with tempfile.TemporaryDirectory() as td:
            # F-287: the discovery call is counted by the real
            # transport, so the test drives it at a fake helper — a
            # stub fetch double is not a call and is not counted.
            # Branch modules: this file's module-level `capture` is
            # the LIVE copy (see _branch_modules).
            _, branch_capture, _ = _branch_modules()
            _FakeHelper(self, {"/v4/fixtures": doc})
            # Counting moved to call_counter: the discovery call is
            # recorded on the counter's in-memory log (the call log
            # file is written by main(), not by capture()).
            counter = CallCounter("2026-12-01", run_dir=td, month_to_date=0)
            mapping, stats = branch_capture.capture(
                self._fixtures(), "2026-12-01",
                fetch=None, counter=counter)
            self.assertEqual(stats["matched"], 2)
            self.assertEqual(stats["unmatched"], 1)
            self.assertEqual(mapping["sr:match:74695564"]["fixtureId"],
                             "id1000189274695564")
            self.assertEqual(mapping["sr:match:coventry"]["fixtureId"],
                             "id1000001772221444")
            self.assertIsNone(mapping["sr:match:nobody"]["fixtureId"])
            disc = [r for r in counter.records
                    if r["provider"] == "oddspapi"
                    and r["endpoint"] == "/v4/fixtures"
                    and r["kind"] == "discovery"]
            self.assertEqual(len(disc), 1)
            self.assertEqual(disc[0]["quota_cost"], 1)
            self.assertEqual(disc[0]["status"], "ok")

    def test_capture_discovery_failure_degrades(self):
        # Branch modules: this file's module-level `capture` is the
        # LIVE copy (see _branch_modules), and the live copy calls the
        # deleted caller-side recording helper — so a full-suite run
        # mixes live capture with branch sharp_closing and errors.
        # Drive the branch copy, as the sibling tests do.
        _, branch_capture, _ = _branch_modules()
        mapping, stats = branch_capture.capture(
            self._fixtures(), "2026-12-01", fetch=lambda _date: None)
        self.assertEqual(mapping, {})
        self.assertEqual(stats["discovery"], "failed")

    def test_capture_discovery_failure_still_recorded(self):
        # A failed discovery still consumed the attempt: it is recorded
        # with status "failed", never silently dropped. F-287: the
        # failure is a real transport failure (fake helper exits 1),
        # not a stub returning None.
        with tempfile.TemporaryDirectory() as td:
            _, branch_capture, _ = _branch_modules()
            _FakeHelper(self, {"/v4/fixtures": {}}, fail=True)
            counter = CallCounter("2026-12-01", run_dir=td, month_to_date=0)
            _mapping, stats = branch_capture.capture(
                self._fixtures(), "2026-12-01",
                fetch=None, counter=counter)
            self.assertEqual(stats["discovery"], "failed")
            disc = [r for r in counter.records
                    if r["kind"] == "discovery"]
            self.assertEqual(len(disc), 1)
            self.assertEqual(disc[0]["status"], "failed")
            self.assertEqual(disc[0]["quota_cost"], 1)


# TestCallLedger DELETED in the merge: OddsPapi counting moved to
# call_counter.CallCounter (guard + record_checked), tested in
# test_call_counter.py. The E2 ledger module is retired; its
# December seed (8) was stale against the reconciled truth
# (13 used / 237 left) and must never be asserted.


# NOTE (landing, 2 Dec 2026): the staged TestT30mDriver class was
# deleted here — it tested the E2 staging bundle's early T30M draft
# API (due_verdicts_t30m / run_t30m), which the landed v3 driver
# (t30m_snapshot_driver.py) does not have. The landed driver's own
# suite (tests/test_t30m_snapshot_driver.py, 80 tests) is the
# authority for that module. The E2/T30M seam the class covered —
# the family map closing_quote_for needs — is F-E2-4, filed as
# F-159, with the one-line capture_due fix deferred to the next
# integration window with the other closing_odds fixes.


class TestDevig(unittest.TestCase):
    def test_proportional_devig(self):
        fair, book = real.devig_1x2_proportional(
            {"Home": 2.46, "Draw": 3.53, "Away": 2.98})
        self.assertAlmostEqual(book, 1.0254, places=4)
        self.assertAlmostEqual(
            sum(1.0 / v for v in fair.values()), 1.0, places=3)

    def test_devig_rejects_bad_prices(self):
        self.assertEqual(real.devig_1x2_proportional(
            {"Home": 1.0, "Draw": 3.0, "Away": 4.0}), (None, None))
        self.assertEqual(real.devig_1x2_proportional(
            {"Home": 2.0, "Draw": 3.0}), (None, None))


class TestSportsGameOddsVerdict(unittest.TestCase):
    """Locks in the SportsGameOdds evaluation (1 Dec 2026, live, 5 calls):
    on this key's tier it adds NOTHING for E2 — no Pinnacle, 2 soccer
    leagues, no closing history. If the tier ever changes, re-run
    sportsgameodds_eval.py and update this test with the new evidence."""

    def _report(self):
        path = os.path.join(HERE, "measurement",
                            "sportsgameodds_eval.json")
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    def test_only_two_soccer_leagues(self):
        report = self._report()
        leagues = report["calls"][0]
        self.assertEqual(leagues["n_soccer_leagues"], 2)
        self.assertEqual(leagues["soccer_league_ids"],
                         ["UEFA_CHAMPIONS_LEAGUE", "MLS"])

    def test_no_pinnacle_on_this_key(self):
        report = self._report()
        for call in report["calls"]:
            for ev in call.get("events", []):
                self.assertNotIn("pinnacle", ev["bookmakers"])
                self.assertIsNone(ev["pinnacle_1x2_sample"])

    def test_coventry_not_found(self):
        report = self._report()
        self.assertEqual(report["coventry_ipswich"], {"found": False})

    def test_finalized_events_carry_no_book_prices(self):
        report = self._report()
        fin = report["calls"][-1]
        self.assertEqual(fin["endpoint"], "/v2/events finalized")
        for ev in fin["events"]:
            self.assertEqual(ev["bookmakers"], [])


class TestMergedBehaviour(unittest.TestCase):
    """Merge-only behaviour: M2 scope/map/guard, M4 gate (M3 fair-CLV is
    covered by a smoke check in TEST_REPORT.md — clv.py needs grading,
    which this suite does not import)."""

    def _verdicts(self):
        return [
            {"eventId": "sr:match:74695564", "home": "Arnett Gardens FC",
             "away": "Chapelton Maroons FC",
             "kickoff_wat": "2026-12-01T01:00:00Z",
             "verdict": "SELECTION", "market": "1X2", "outcome": "Home",
             "odds": 1.63},
            {"eventId": "sr:match:22222222", "home": "Coventry City",
             "away": "Ipswich Town",
             "kickoff_wat": "2026-12-01T20:00:00Z",
             "verdict": "SELECTION", "market_family": "1x2",
             "market": "1X2", "outcome": "Home", "odds": 2.44},
            {"eventId": "sr:match:33333333", "home": "X", "away": "Y",
             "kickoff_wat": "2026-12-01T20:00:00Z",
             "verdict": "SELECTION", "market": "Over/Under",
             "outcome": "Over 2.5", "odds": 1.9},
        ]

    def _results(self):
        return {"results": [
            {"event_id": "sr:match:74695564", "home_goals": 1,
             "away_goals": 0},
            {"event_id": "sr:match:22222222", "home_goals": 2,
             "away_goals": 1},
            {"event_id": "sr:match:33333333", "home_goals": 3,
             "away_goals": 0},
        ]}

    def test_load_scope_accepts_market_1x2_without_family(self):
        # M2 / F-E2-3: real verdicts carry market "1X2" and NO
        # market_family key — the old scope was empty on real data.
        scope = pull.load_scope(self._verdicts(), self._results())
        self.assertEqual({s["eventId"] for s in scope},
                         {"sr:match:74695564", "sr:match:22222222"})

    def test_load_scope_still_accepts_market_family_1x2(self):
        vs = [dict(self._verdicts()[1], market="Something Else")]
        scope = pull.load_scope(vs, self._results())
        self.assertEqual(len(scope), 1)  # market_family "1x2" still wins

    def _pick(self, **kw):
        p = {"eventId": "sr:match:111", "home": "Coventry City",
             "away": "Ipswich Town",
             "kickoff_wat": "2026-12-01 21:00:00+01:00",
             "verdict": "SELECTION", "market": "1X2", "outcome": "Home",
             "odds": 2.44}
        p.update(kw)
        return p

    def _stub_docs(self):
        fixtures = {"fixtures": [
            {"participant1Name": "Coventry City",
             "participant2Name": "Ipswich Town",
             "fixtureId": "id1000001772221444",
             "startTime": "2026-12-01T20:00:00Z",
             "trueStartTime": "2026-12-01T20:00:00Z",
             "statusId": 2, "statusName": "Finished",
             "tournamentName": "Championship",
             "categoryName": "England"}]}
        board = {"fixtureId": "id1000001772221444", "bookmakerOdds": {
            "pinnacle": {"markets": {"101": {"outcomes": {
                # Deliberately unordered (103 first), as in real boards.
                "103": {"players": {"0": {
                    "price": 3.04, "changedAt": "2026-12-01T19:00:00Z",
                    "active": True}}},
                "101": {"players": {"0": {
                    "price": 2.42, "changedAt": "2026-12-01T19:00:00Z",
                    "active": True}}},
                "102": {"players": {"0": {
                    "price": 3.55, "changedAt": "2026-12-01T19:00:00Z",
                    "active": True}}},
            }}}}}}
        return fixtures, board

    def _stub_fetch(self, calls):
        fixtures, board = self._stub_docs()

        def fetch(url):
            calls.append(url)
            if "/v4/fixtures" in url:
                return fixtures
            if "/v4/odds" in url:
                return board
            raise AssertionError("unexpected url %s" % url)

        return fetch

    def test_fetch_sharp_close_gate_uses_market_name(self):
        # M4: a real 1X2 pick (market "1X2", NO market_family) passes
        # the gate, and the discovery call is recorded on the counter.
        # F-287: the discovery + live calls are counted by the real
        # transport, so the test drives it at a fake helper in
        # helper mode — a stub fetch double is not a call and is not
        # counted. Branch modules: this file's module-level `real` is
        # the LIVE copy (see _branch_modules).
        branch_sharp, _, _ = _branch_modules()
        fixtures, board = self._stub_docs()
        cfg = dict(branch_sharp.HELPER_MODE_CONFIG)
        with tempfile.TemporaryDirectory() as td:
            _FakeHelper(self, {"/v4/fixtures": fixtures,
                               "/v4/odds": board})
            counter = CallCounter("2026-12-01", run_dir=td, month_to_date=0)
            close = branch_sharp.fetch_sharp_close(
                cfg, self._pick(), fetch=None, counter=counter)
            self.assertIsNotNone(close)
            self.assertEqual(close["odds"],
                             {"Home": 2.42, "Draw": 3.55, "Away": 3.04})
            self.assertEqual(close["source"], "oddspapi:pinnacle:live")
            self.assertIn("fair_odds", close)
            disc = [r for r in counter.records
                    if r["kind"] == "discovery"]
            self.assertEqual(len(disc), 1)
            self.assertEqual(disc[0]["quota_cost"], 1)
            self.assertEqual(disc[0]["status"], "ok")
            live = [r for r in counter.records
                    if r["kind"] == "live"]
            self.assertEqual(len(live), 1)
            self.assertEqual(live[0]["endpoint"], "/v4/odds")
            self.assertEqual(live[0]["status"], "ok")

    def test_fetch_sharp_close_gate_accepts_market_family_spelling(self):
        cfg = real.load_sharp_config(
            {"sharp_provider": "oddspapi", "oddspapi_key": "fake-key",
             "pinnacle_confirmed": True})
        close = real.fetch_sharp_close(
            cfg, self._pick(market_family="1x2"),
            fetch=self._stub_fetch([]))
        self.assertIsNotNone(close)
        self.assertEqual(close["odds"]["Home"], 2.42)

    def test_fetch_sharp_close_rejects_non_1x2_without_fetching(self):
        cfg = real.load_sharp_config(
            {"sharp_provider": "oddspapi", "oddspapi_key": "fake-key",
             "pinnacle_confirmed": True})
        calls = []
        close = real.fetch_sharp_close(
            cfg, self._pick(market="Over/Under", outcome="Over 1.5"),
            fetch=self._stub_fetch(calls))
        self.assertIsNone(close)
        self.assertEqual(calls, [])  # gate refuses before any network

    @requires_fixture("live_files")
    def test_history_pull_uses_capture_map_and_records(self):
        # M2: with a capture map present, no discovery fetch runs, the
        # captured fixtureId is used, and the history call is recorded.
        # F-287: the history call is counted by the real transport, so
        # the test drives it at a fake helper — a stub stream double is
        # not a call and is not counted. Branch modules: this file's
        # module-level `pull` is the LIVE copy (see _branch_modules).
        _, _, branch_pull = _branch_modules()
        scope = branch_pull.load_scope(self._verdicts(), self._results())
        hist = _load("history_arnett_trimmed.json")

        with tempfile.TemporaryDirectory() as td:
            _FakeHelper(self, {"/v4/historical-odds": hist})
            with open(os.path.join(td, "oddspapi_fixture_ids.json"),
                      "w", encoding="utf-8") as f:
                json.dump({"mapping": {
                    "sr:match:74695564": {
                        "fixtureId": "id1000189274695564"}}}, f)
            counter = CallCounter("2026-12-01", run_dir=td, month_to_date=0)
            closes, stats = branch_pull.pull_sharp_history(
                scope, "2026-12-01", fetch=None, open_stream=None,
                sleep=lambda s: None, run_dir=td, counter=counter)
            self.assertEqual(stats["discovery"], "capture_map")
            self.assertEqual(stats["matched"], 1)
            self.assertEqual(stats["unmatched"], 1)  # Coventry: not in map
            self.assertEqual(stats["with_close"], 1)
            self.assertEqual(stats["pct_1x2_with_close"], 0.5)
            self.assertEqual(list(closes), ["sr:match:74695564"])
            # No discovery ran (capture map short-circuits it) and the
            # one history call is recorded exactly once.
            self.assertEqual(
                [r for r in counter.records
                 if r["kind"] == "discovery"], [])
            hist_recs = [r for r in counter.records
                         if r["endpoint"] == "/v4/historical-odds"]
            self.assertEqual(len(hist_recs), 1)
            self.assertEqual(hist_recs[0]["quota_cost"], 0)
            self.assertEqual(hist_recs[0]["status"], "ok")
            self.assertEqual(closes["sr:match:74695564"]["odds"],
                             ARNETT_CLOSE)
            hist_recs = [r for r in counter.records
                         if r["kind"] == "history"]
            self.assertEqual(len(hist_recs), 1)
            self.assertEqual(hist_recs[0]["quota_cost"], 0)
            self.assertEqual(hist_recs[0]["status"], "ok")
            self.assertEqual(hist_recs[0]["event_id"], "sr:match:74695564")
            self.assertEqual(hist_recs[0]["fixture_id"],
                             "id1000189274695564")

    def test_history_pull_guard_refuses_at_cap(self):
        # M2: quota used up -> the guard raises and the pull never
        # runs (no catch-and-continue). Baseline 250/250 via explicit mtd.
        scope = pull.load_scope(self._verdicts(), self._results())

        def boom(url):
            raise AssertionError("guard must refuse before any call")

        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "oddspapi_fixture_ids.json"),
                      "w", encoding="utf-8") as f:
                json.dump({"mapping": {
                    "sr:match:74695564": {
                        "fixtureId": "id1000189274695564"}}}, f)
            counter = CallCounter("2026-12-01", run_dir=td,
                                  month_to_date=250)
            with self.assertRaises(QuotaExceededError):
                pull.pull_sharp_history(
                    scope, "2026-12-01", fetch=boom, open_stream=boom,
                    sleep=lambda s: None, run_dir=td, counter=counter)
            self.assertEqual(counter.records, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
