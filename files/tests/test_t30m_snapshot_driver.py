"""T-30m snapshot driver tests.

Run:
    T30M_MODULES_DIR=<dir with closing_odds.py, closing_odds_snapshot.py,
                      oracle_clv.py>
    T30M_DRIVER_DIR=<dir with t30m_snapshot_driver.py>
    T30M_TMPDIR=<scratch dir; /tmp is full, do not use it>
    python3 tests/test_t30m_snapshot_driver.py

Defaults: T30M_MODULES_DIR = the live pipeline files dir (read-only);
T30M_DRIVER_DIR = this staging dir. The driver imports its siblings
from the modules dir, exactly as it will once landed in the files dir.

Required coverage (task): a strictly-before-kickoff boundary test and
a missed-snapshot test. Missing is None, never 0, end to end.

The payload fixture is LIVE-SHAPE, taken from a real 1 Dec E2 payload
(raw/odds/74695564.json): Over/Under is one row per line (id 18,
specifiers total=0.5..4.5), Home/Away O/U are one row per line (ids
19/20), DNB is id "11" (not "20" as closing_odds_snapshot.py assumes),
1X2/DNB carry specifier None, and real verdicts carry NO market_id.
Every test that would have passed against a toy single-row book but
failed against the live shape is here on purpose.
"""

import contextlib
import fcntl
import io
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

LIVE_DIR = "/home/hatch/workspace/goals/daily-oracle-report-pipeline/files"
MODULES_DIR = os.environ.get("T30M_MODULES_DIR", LIVE_DIR)
_STAGING_DRIVER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DRIVER_DIR = os.environ.get("T30M_DRIVER_DIR", _STAGING_DRIVER_DIR)
sys.path.insert(0, MODULES_DIR)
sys.path.insert(0, DRIVER_DIR)

import t30m_snapshot_driver as drv

TMPROOT = os.environ.get("T30M_TMPDIR") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "tmp")
os.makedirs(TMPROOT, exist_ok=True)

KO = datetime(2026, 12, 2, 15, 0, tzinfo=timezone.utc)
NOW_T30 = datetime(2026, 12, 2, 14, 30, tzinfo=timezone.utc)  # 30 min out
NOW_RESOLVE = KO + timedelta(hours=2)  # scoring time: after kickoff
EID = "sr:match:12345678"


def iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _ou_row(line, over, under):
    return {"id": "18", "name": "Over/Under", "desc": "Over/Under",
            "specifier": f"total={line}", "outcomes": [
                {"desc": f"Over {line}", "odds": over, "isActive": True},
                {"desc": f"Under {line}", "odds": under, "isActive": True}]}


def _tt_rows(market_id, name, lines):
    return [{"id": market_id, "name": name, "desc": name,
             "specifier": f"total={line}", "outcomes": [
                 {"desc": f"Over {line}", "odds": over, "isActive": True},
                 {"desc": f"Under {line}", "odds": under, "isActive": True}]}
            for line, over, under in lines]


def payload_live():
    """Raw E2 payload shape, live values (see module docstring).

    All pairs corroborate (implied overround > 1). DNB is id "11";
    Away O/U is id "20" -- which is the id closing_odds_snapshot.py
    still uses for its dnb field (see the fields test). Every market
    row carries its real specifier (None for 1X2/DNB).
    """
    return {"eventId": EID, "matchStatus": "Not start",
            "estimateStartTime": int(KO.timestamp() * 1000),
            "markets": [
        {"id": "1", "name": "1X2", "desc": "1X2", "specifier": None,
         "outcomes": [
            {"desc": "Home", "odds": 2.50, "isActive": True},
            {"desc": "Draw", "odds": 3.50, "isActive": True},
            {"desc": "Away", "odds": 2.90, "isActive": True}]},
        _ou_row("0.5", 1.03, 10.00),
        _ou_row("1.5", 1.19, 4.30),
        _ou_row("2.5", 1.63, 2.20),
        _ou_row("3.5", 2.50, 1.48),
        _ou_row("4.5", 4.40, 1.18),
        {"id": "29", "name": "GG/NG", "desc": "GG/NG", "specifier": None,
         "outcomes": [
            {"desc": "Yes", "odds": 1.70, "isActive": True},
            {"desc": "No", "odds": 2.10, "isActive": True}]},
        {"id": "10", "name": "Double Chance", "desc": "Double Chance",
         "specifier": None, "outcomes": [
            {"desc": "Home or Draw", "odds": 1.35, "isActive": True},
            {"desc": "Home or Away", "odds": 1.25, "isActive": True},
            {"desc": "Draw or Away", "odds": 1.55, "isActive": True}]},
        {"id": "11", "name": "Draw No Bet", "desc": "Draw No Bet",
         "specifier": None, "outcomes": [
            {"desc": "Home", "odds": 1.85, "isActive": True},
            {"desc": "Away", "odds": 1.95, "isActive": True}]},
        {"id": "64", "name": "1st Half - Draw No Bet",
         "desc": "1st Half - Draw No Bet", "specifier": None, "outcomes": [
            {"desc": "Home", "odds": 1.90, "isActive": True},
            {"desc": "Away", "odds": 1.90, "isActive": True}]},
    ] + _tt_rows("19", "Home O/U", [("0.5", 1.10, 6.50), ("1.5", 1.65, 2.15),
                                    ("2.5", 2.60, 1.45)])
      + _tt_rows("20", "Away O/U", [("0.5", 1.05, 8.00), ("1.5", 1.55, 2.30),
                                    ("2.5", 2.40, 1.55)])}


def book_1x2(home=2.50, draw=3.50, away=2.90):
    return [{"id": "1", "name": "1X2", "desc": "1X2", "specifier": "",
             "outcomes": {"Home": home, "Draw": draw, "Away": away}}]


def pick_1x2_home():
    # Real 1 Dec verdict shape: NO market_id.
    return {"market": "1X2", "market_id": None, "specifier": "",
            "outcome": "Home", "market_family": "1x2"}


def pick_ou25_over():
    # Real verdict shape: specifier-carrying pick, no market_id.
    return {"market": "Over/Under", "market_id": None,
            "specifier": "total=2.5", "outcome": "Over 2.5",
            "market_family": "totals"}


def pick_dnb_home():
    return {"market": "Draw No Bet", "market_id": None, "specifier": "",
            "outcome": "Home", "market_family": "draw_no_bet"}


def write_snapshot_file(run_dir, retrieved_at, book, kickoff=KO, event_id=EID):
    snap_dir = os.path.join(run_dir, "closing_snapshots")
    os.makedirs(snap_dir, exist_ok=True)
    snap = {"eventId": event_id,
            "retrieved_at": iso(retrieved_at) if retrieved_at else None,
            "kickoff_utc": iso(kickoff), "snapshot_window": "T-25..35",
            "fields": {}, "book": book}
    path = os.path.join(
        snap_dir, f"snapshot_{retrieved_at.strftime('%Y%m%dT%H%M%SZ')}.json"
        if retrieved_at else "snapshot_undated.json")
    with open(path, "w") as f:
        json.dump({"retrieved_at": iso(retrieved_at) if retrieved_at else None,
                   "snapshot_window": "T-25..35", "snapshots": [snap]}, f)
    return path


class FetchTransportTest(unittest.TestCase):
    def test_fetch_retries_five_times_with_growing_backoff(self):
        calls, sleeps = [], []

        def fake_run(*a, **k):
            calls.append(1)
            if len(calls) < 5:
                return SimpleNamespace(returncode=7, stdout="")
            return SimpleNamespace(
                returncode=0, stdout=json.dumps({"data": {"markets": []}}))

        out = drv.fetch_event_5(EID, run=fake_run, sleep=sleeps.append)
        self.assertEqual(out, {"markets": []})
        self.assertEqual(len(calls), 5)
        self.assertEqual(sleeps, [1.0, 2.0, 4.0, 8.0])

    def test_fetch_all_five_fail_returns_none(self):
        calls, sleeps = [], []

        def fake_run(*a, **k):
            calls.append(1)
            return SimpleNamespace(returncode=7, stdout="")

        out = drv.fetch_event_5(EID, run=fake_run, sleep=sleeps.append)
        self.assertIsNone(out)
        self.assertEqual(len(calls), 5)
        self.assertEqual(len(sleeps), 4)  # no sleep after the last attempt

    def test_fetch_bad_json_retries_then_none(self):
        calls = []

        def fake_run(*a, **k):
            calls.append(1)
            return SimpleNamespace(returncode=0, stdout="not json {")

        out = drv.fetch_event_5(EID, run=fake_run, sleep=lambda s: None)
        self.assertIsNone(out)
        self.assertEqual(len(calls), 5)

    def test_fetch_timeout_then_success(self):
        calls = []

        def fake_run(*a, **k):
            calls.append(1)
            if len(calls) == 1:
                raise subprocess.TimeoutExpired(cmd="curl", timeout=25)
            return SimpleNamespace(
                returncode=0, stdout=json.dumps({"data": {"markets": []}}))

        out = drv.fetch_event_5(EID, run=fake_run, sleep=lambda s: None)
        self.assertEqual(out, {"markets": []})
        self.assertEqual(len(calls), 2)

    def test_fetch_success_first_try_no_sleep(self):
        sleeps = []

        def fake_run(*a, **k):
            return SimpleNamespace(
                returncode=0, stdout=json.dumps({"data": {"markets": []}}))

        out = drv.fetch_event_5(EID, run=fake_run, sleep=sleeps.append)
        self.assertEqual(out, {"markets": []})
        self.assertEqual(sleeps, [])

    def test_fetch_uses_fail_and_max_filesize(self):
        seen_argv = []

        def fake_run(argv, **k):
            seen_argv.append(argv)
            return SimpleNamespace(
                returncode=0, stdout=json.dumps({"data": {"markets": []}}))

        drv.fetch_event_5(EID, run=fake_run, sleep=lambda s: None)
        self.assertIn("--fail", seen_argv[0])
        self.assertIn("--max-filesize", seen_argv[0])
        self.assertIn(str(drv.MAX_FILESIZE), seen_argv[0])

    def test_fetch_http_error_body_is_rejected(self):
        # --fail turns a 404/500 into a nonzero curl exit; a body that
        # parses as a JSON dict must never be accepted as a payload.
        calls = []

        def fake_run(*a, **k):
            calls.append(1)
            return SimpleNamespace(returncode=22, stdout='{"code": 404}')

        out = drv.fetch_event_5(EID, run=fake_run, sleep=lambda s: None)
        self.assertIsNone(out)
        self.assertEqual(len(calls), 5)

    def test_fetch_wrong_event_id_is_rejected(self):
        def fake_run(*a, **k):
            return SimpleNamespace(returncode=0, stdout=json.dumps(
                {"data": {"eventId": "sr:match:99999999", "matchStatus": "Not start",
                          "markets": []}}))

        out = drv.fetch_event_5(EID, run=fake_run, sleep=lambda s: None)
        self.assertIsNone(out)

    def test_fetch_in_play_payload_is_rejected(self):
        def fake_run(*a, **k):
            return SimpleNamespace(returncode=0, stdout=json.dumps(
                {"data": {"eventId": EID, "matchStatus": "In play",
                          "markets": []}}))

        out = drv.fetch_event_5(EID, run=fake_run, sleep=lambda s: None)
        self.assertIsNone(out)

    def test_fetch_payload_without_markets_is_rejected(self):
        def fake_run(*a, **k):
            return SimpleNamespace(returncode=0, stdout=json.dumps(
                {"data": {"eventId": EID, "matchStatus": "Not start"}}))

        out = drv.fetch_event_5(EID, run=fake_run, sleep=lambda s: None)
        self.assertIsNone(out)

    def test_fetch_deeply_nested_json_does_not_kill_tick(self):
        calls = []

        def fake_run(*a, **k):
            calls.append(1)
            return SimpleNamespace(returncode=0,
                                   stdout="[" * 1200 + "]" * 1200)

        out = drv.fetch_event_5(EID, run=fake_run, sleep=lambda s: None)
        self.assertIsNone(out)
        self.assertEqual(len(calls), 5)

    def test_module_uses_no_url_opener(self):
        with open(drv.__file__) as f:
            src = f.read()
        self.assertNotIn("urllib", src)
        self.assertNotIn("urlopen", src)
        self.assertNotIn("requests.", src)

    def test_quote_eid_encodes_reserved_chars(self):
        self.assertEqual(drv._quote_eid("sr:match:12345678"), "sr%3Amatch%3A12345678")
        # Adversarial ids must never escape the query string.
        enc = drv._quote_eid("../../etc/passwd?x=1&y=2")
        self.assertNotIn("/", enc)
        self.assertNotIn("?", enc)
        self.assertNotIn("&", enc)
        self.assertNotIn("=", enc)
        self.assertIn("%2F", enc)

    def test_num_rejects_non_finite(self):
        self.assertIsNone(drv._num(float("inf")))
        self.assertIsNone(drv._num(float("-inf")))
        self.assertIsNone(drv._num(float("nan")))
        self.assertEqual(drv._num("2.50"), 2.50)
        self.assertIsNone(drv._num("1.00"))  # odds must exceed 1.0


class DueWindowTest(unittest.TestCase):
    def test_due_window_boundaries(self):
        # Second precision: every timestamp in the repo is ISO seconds.
        now = datetime(2026, 12, 2, 14, 30, tzinfo=timezone.utc)
        cases = [(25 * 60, False), (25 * 60 + 1, True), (30 * 60, True),
                 (35 * 60, True), (35 * 60 + 1, False), (10 * 60, False),
                 (-300, False)]
        for secs, expected in cases:
            fx = {"eventId": EID,
                  "kickoff_wat": iso(now + timedelta(seconds=secs))}
            got = drv.due_fixtures([fx], now)
            self.assertEqual(bool(got), expected, f"secs={secs}")

    def test_fixture_without_kickoff_is_never_due(self):
        now = NOW_T30
        self.assertEqual(drv.due_fixtures([{"eventId": EID}], now), [])
        self.assertEqual(
            drv.due_fixtures([{"eventId": EID, "kickoff_wat": "junk"}], now), [])

    def test_unparseable_wat_falls_back_to_valid_utc(self):
        # A truthy-but-unparseable kickoff_wat must not block a valid
        # kickoff_utc (the old `or` fallback only fired on falsy wat).
        fx = {"eventId": EID, "kickoff_wat": "junk",
              "kickoff_utc": iso(KO)}
        self.assertEqual(len(drv.due_fixtures([fx], NOW_T30)), 1)

    def test_naive_now_is_read_as_utc_not_a_crash(self):
        fx = {"eventId": EID, "kickoff_wat": iso(KO)}
        naive = datetime(2026, 12, 2, 14, 30)  # no tzinfo
        self.assertEqual(len(drv.due_fixtures([fx], naive)), 1)


class NormalizeTest(unittest.TestCase):
    def test_normalize_list_outcomes_to_dict(self):
        payload = {"markets": [
            {"id": "1", "name": "1X2", "desc": "1X2", "specifier": None,
             "outcomes": [
                {"desc": "Home", "odds": 2.5, "isActive": True},
                {"desc": "Draw", "odds": 3.5, "isActive": False},
                {"desc": "Away", "odds": 0.99, "isActive": True},
                {"desc": "Void", "odds": None, "isActive": True}]}]}
        book = drv._normalize_markets(payload)
        self.assertEqual(book, [{"id": "1", "name": "1X2", "desc": "1X2",
                                 "specifier": "",
                                 "outcomes": {"Home": 2.5}}])

    def test_normalize_dict_outcomes_passthrough(self):
        payload = {"markets": [
            {"id": "18", "name": "Over/Under", "desc": "Over/Under",
             "specifier": "total=2.5",
             "outcomes": {"Over 2.5": 1.8, "Under 2.5": 2.0, "Bad": "x"}}]}
        book = drv._normalize_markets(payload)
        self.assertEqual(book[0]["outcomes"], {"Over 2.5": 1.8, "Under 2.5": 2.0})
        self.assertEqual(book[0]["specifier"], "total=2.5")

    def test_normalize_carries_specifier_per_line(self):
        # REGRESSION (correctness review): dropping the specifier made
        # every specifier-carrying pick (104/180 real verdicts)
        # unresolvable, because closing_quote_for requires sp == spec.
        book = drv._normalize_markets(payload_live())
        ou = [m for m in book if m["id"] == "18"]
        self.assertEqual(len(ou), 5)
        self.assertEqual([m["specifier"] for m in ou],
                         ["total=0.5", "total=1.5", "total=2.5",
                          "total=3.5", "total=4.5"])
        self.assertEqual([m["specifier"] for m in book if m["id"] == "1"],
                         [""])

    def test_normalize_drops_int_inactive_outcomes(self):
        # REGRESSION (re-review finding 1): the live payload uses INT
        # isActive (1/0), and `0 is False` is False in CPython, so the
        # old `is False` check let suspended legs survive. Four
        # inactive outcomes exist in the real 1 Dec payload.
        payload = {"markets": [
            {"id": "60180", "name": "Over/Under - Early Goals",
             "desc": "Over/Under - Early Goals",
             "specifier": "minsnr=10|total=1.5", "outcomes": [
                {"desc": "Over 1.5", "odds": 1.17, "isActive": 1},
                {"desc": "Under 1.5", "odds": 4.30, "isActive": 0}]},
            {"id": "1", "name": "1X2", "desc": "1X2", "specifier": None,
             "outcomes": [
                {"desc": "Home", "odds": 2.50, "isActive": 1},
                {"desc": "Draw", "odds": 3.50, "isActive": 0},
                # No isActive at all: kept (absent means unknown).
                {"desc": "Away", "odds": 2.90}]},
        ]}
        book = drv._normalize_markets(payload)
        by_id = {m["id"]: m["outcomes"] for m in book}
        self.assertEqual(by_id["60180"], {"Over 1.5": 1.17})
        self.assertEqual(by_id["1"], {"Home": 2.50, "Away": 2.90})

    def test_prices_for_pick_no_identifier_returns_empty(self):
        # REGRESSION (re-review finding 5): with neither identifier
        # the old whole-book fallback resolved by insertion order --
        # five rows share (total=2.5, "Over 2.5") at five prices.
        # Fail closed instead: no identifier, no price.
        book = drv._normalize_markets(payload_live())
        self.assertEqual(drv._prices_for_pick(book), {})
        self.assertEqual(drv._prices_for_pick(book, None, None), {})
        # REGRESSION (correctness review): keying by (name, spec)
        # collapsed the five OU rows to one (last wins, 4.5 only).
        book = drv._normalize_markets(payload_live())
        prices = drv._prices_from_book(book)
        ou_keys = [k for k in prices if k[0].startswith("Over/Under#")]
        self.assertEqual(len(ou_keys), 5)
        # Unscoped resolution still finds the right line by outcome.
        import closing_odds as co_mod
        odds, usable, _ = co_mod.closing_quote_for(pick_ou25_over(), prices)
        self.assertEqual(odds, 1.63)
        self.assertTrue(usable)
        ou45 = dict(pick_ou25_over(), specifier="total=4.5",
                    outcome="Over 4.5")
        odds45, usable45, _ = co_mod.closing_quote_for(ou45, prices)
        self.assertEqual(odds45, 4.40)
        self.assertTrue(usable45)

    def test_flatten_book_restores_ou_fields(self):
        # REGRESSION (correctness review): feeding the unflattened
        # book to parse_odds_snapshot left ou15/ou25 as None.
        book = drv._normalize_markets(payload_live())
        import closing_odds_snapshot as snap_mod
        fields = snap_mod.parse_odds_snapshot({"markets": drv._flatten_book(book)})
        self.assertEqual(fields["ou15"], {"Over 1.5": 1.19, "Under 1.5": 4.30})
        self.assertEqual(fields["ou25"], {"Over 2.5": 1.63, "Under 2.5": 2.20})
        self.assertEqual(fields["ou35"], {"Over 3.5": 2.50, "Under 3.5": 1.48})
        self.assertEqual(fields["tt_home_05"], {"Over 0.5": 1.10})
        self.assertEqual(fields["tt_away_05"], {"Over 0.5": 1.05})
        # The flattened book is fields-only: its specifiers are blank.
        flat = drv._flatten_book(book)
        self.assertTrue(all(m["specifier"] == "" for m in flat))
        self.assertEqual(len([m for m in flat if m["id"] == "18"]), 1)


class SnapshotTest(unittest.TestCase):
    def test_snapshot_fixture_extracts_fields(self):
        snap = drv.snapshot_fixture(EID, KO, NOW_T30,
                                    fetch=lambda eid: payload_live(),
                                    clock=lambda: NOW_T30)
        self.assertIsNotNone(snap)
        self.assertEqual(snap["eventId"], EID)
        self.assertEqual(snap["retrieved_at"], iso(NOW_T30))
        self.assertEqual(snap["kickoff_utc"], iso(KO))
        self.assertEqual(snap["fields"]["1x2"],
                         {"Home": 2.5, "Draw": 3.5, "Away": 2.9})
        self.assertEqual(snap["fields"]["ou25"],
                         {"Over 2.5": 1.63, "Under 2.5": 2.20})
        self.assertEqual(snap["fields"]["btts"], {"Yes": 1.7, "No": 2.1})
        # 1X2 + 5 OU + GG/NG + DC + DNB + 1H DNB + 3 Home O/U + 3 Away O/U
        self.assertEqual(len(snap["book"]), 16)

    def test_snapshot_dnb_field_is_away_ou_in_live_parser(self):
        # PINNED live-parser behaviour (NOT this driver's bug):
        # closing_odds_snapshot picks dnb by market_id "20", which is
        # Away O/U in the live payload, so fields["dnb"] is the Away
        # O/U block whenever Away O/U exists. The DNB CLOSE itself
        # comes from the full book (see pick_entries tests) and is
        # unaffected. Flagged for the integration coordinator.
        snap = drv.snapshot_fixture(EID, KO, NOW_T30,
                                    fetch=lambda eid: payload_live(), clock=lambda: NOW_T30)
        self.assertEqual(snap["fields"]["dnb"],
                         {"Over 0.5": 1.05, "Under 0.5": 8.00,
                          "Over 1.5": 1.55, "Under 1.5": 2.30,
                          "Over 2.5": 2.40, "Under 2.5": 1.55})

    def test_snapshot_fixture_fetch_failure_returns_none(self):
        # MISSED SNAPSHOT: fetch fails -> no snapshot, retried next tick.
        snap = drv.snapshot_fixture(EID, KO, NOW_T30, fetch=lambda eid: None, clock=lambda: NOW_T30)
        self.assertIsNone(snap)

    def test_snapshot_fixture_at_kickoff_returns_none(self):
        snap = drv.snapshot_fixture(EID, KO, KO, fetch=lambda eid: payload_live())
        self.assertIsNone(snap)

    def test_snapshot_fixture_after_kickoff_returns_none(self):
        snap = drv.snapshot_fixture(
            EID, KO, KO + timedelta(minutes=5), fetch=lambda eid: payload_live())
        self.assertIsNone(snap)

    def test_snapshot_stamps_observation_time_not_tick_time(self):
        # A fetch that straddles kickoff must not be backdated as
        # pre-kickoff: the stamp is fetch-completion time.
        observed = KO + timedelta(seconds=1)
        snap = drv.snapshot_fixture(EID, KO, NOW_T30,
                                    fetch=lambda eid: payload_live(),
                                    clock=lambda: observed)
        self.assertIsNone(snap)
        snap2 = drv.snapshot_fixture(EID, KO, NOW_T30,
                                     fetch=lambda eid: payload_live(),
                                     clock=lambda: NOW_T30 + timedelta(seconds=45))
        self.assertIsNotNone(snap2)
        self.assertEqual(snap2["retrieved_at"], iso(NOW_T30 + timedelta(seconds=45)))

    def test_snapshot_payload_kickoff_anchor(self):
        # Payload brought the fixture forward to 14:50: the effective
        # kickoff is the payload's, and the source is recorded.
        earlier = datetime(2026, 12, 2, 14, 50, tzinfo=timezone.utc)
        payload = payload_live()
        payload["estimateStartTime"] = int(earlier.timestamp() * 1000)
        snap = drv.snapshot_fixture(EID, KO, NOW_T30,
                                    fetch=lambda eid: payload,
                                    clock=lambda: NOW_T30)
        self.assertIsNotNone(snap)
        self.assertEqual(snap["kickoff_utc"], iso(earlier))
        self.assertEqual(snap["kickoff_source"], "payload")
        # Payload kickoff already passed at observation time -> no snap.
        past = datetime(2026, 12, 2, 14, 20, tzinfo=timezone.utc)
        payload2 = payload_live()
        payload2["estimateStartTime"] = int(past.timestamp() * 1000)
        self.assertIsNone(drv.snapshot_fixture(
            EID, KO, NOW_T30, fetch=lambda eid: payload2,
            clock=lambda: NOW_T30))

    def test_snapshot_rejects_wrong_event_and_in_play_payload(self):
        wrong = payload_live()
        wrong["eventId"] = "sr:match:99999999"
        self.assertIsNone(drv.snapshot_fixture(
            EID, KO, NOW_T30, fetch=lambda eid: wrong,
            clock=lambda: NOW_T30))
        live = payload_live()
        live["matchStatus"] = "In play"
        self.assertIsNone(drv.snapshot_fixture(
            EID, KO, NOW_T30, fetch=lambda eid: live,
            clock=lambda: NOW_T30))
        empty = {"eventId": EID, "matchStatus": "Not start", "markets": []}
        self.assertIsNone(drv.snapshot_fixture(
            EID, KO, NOW_T30, fetch=lambda eid: empty,
            clock=lambda: NOW_T30))

    def test_pick_entries_use_corroboration(self):
        book = drv._normalize_markets(payload_live())
        entries = drv.pick_entries(EID, [pick_1x2_home()], book, NOW_T30, KO)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["odds"], 2.5)
        self.assertTrue(entries[0]["usable"])
        self.assertEqual(entries[0]["retrieved_at"], iso(NOW_T30))
        self.assertEqual(entries[0]["market"], "1X2")

    def test_pick_entries_specifier_pick_resolves(self):
        # REGRESSION (correctness review): the Over 2.5 pick (real
        # verdict shape, no market_id) previously got NO entry.
        book = drv._normalize_markets(payload_live())
        entries = drv.pick_entries(EID, [pick_ou25_over()], book, NOW_T30, KO)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["odds"], 1.63)
        self.assertTrue(entries[0]["usable"])
        self.assertEqual(entries[0]["specifier"], "total=2.5")

    def test_pick_entries_1x2_and_dnb_do_not_collide(self):
        # REGRESSION (correctness review): both picks share outcome
        # "Home" and real verdicts carry no market_id, so the old
        # (market_id, specifier, outcome) key collapsed them to one.
        book = drv._normalize_markets(payload_live())
        entries = drv.pick_entries(EID, [pick_1x2_home(), pick_dnb_home()],
                                   book, NOW_T30, KO)
        self.assertEqual(len(entries), 2)
        by_market = {e["market"]: e["odds"] for e in entries}
        self.assertEqual(by_market, {"1X2": 2.5, "Draw No Bet": 1.85})

    def test_pick_entries_stale_dnb_id_falls_back_to_name(self):
        # The snapshot parser's DNB id "20" vs the live book's "11":
        # a pick carrying the stale id must still resolve via name.
        book = drv._normalize_markets(payload_live())
        pick = dict(pick_dnb_home(), market_id="20")
        entries = drv.pick_entries(EID, [pick], book, NOW_T30, KO)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["odds"], 1.85)

    def test_pick_entries_name_wins_when_id_disagrees(self):
        # market_id "1" is 1X2 but the pick's market is DNB: the id is
        # stale/wrong, the name is the analyst-selected identifier, so
        # the name decides and the pick resolves to the DNB price --
        # never to the 1X2 price (that was the wrong-close failure).
        book = drv._normalize_markets(payload_live())
        pick = dict(pick_dnb_home(), market_id="1")
        entries = drv.pick_entries(EID, [pick], book, NOW_T30, KO)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["odds"], 1.85)

    def test_pick_entries_id_wins_when_name_matches_nothing(self):
        # A bogus name with a good id resolves to the id's market.
        book = drv._normalize_markets(payload_live())
        pick = dict(pick_dnb_home(), market_id="11", market="Bogus Name")
        entries = drv.pick_entries(EID, [pick], book, NOW_T30, KO)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["odds"], 1.85)

    def test_pick_entries_skip_outcome_off_the_book(self):
        # No market with that name in the book -> no entry (missing,
        # not a guess from another market).
        book = drv._normalize_markets(payload_live())
        pick = {"market": "Nonexistent Market", "market_id": "99",
                "specifier": "", "outcome": "Home", "market_family": "1x2"}
        self.assertEqual(drv.pick_entries(EID, [pick], book, NOW_T30, KO), [])

    def test_pick_entries_skip_outcome_missing_in_its_market(self):
        book = drv._normalize_markets(payload_live())
        pick = {"market": "1X2", "market_id": "1", "specifier": "",
                "outcome": "Home Win", "market_family": "1x2"}
        self.assertEqual(drv.pick_entries(EID, [pick], book, NOW_T30, KO), [])

    def test_pick_entries_resolve_in_own_market_not_first_match(self):
        # REGRESSION: closing_quote_for matches by (specifier, outcome)
        # only, so a DNB "Home" pick against a full book could take the
        # 1X2 "Home" price (2.50) instead of the DNB price (1.85).
        book = drv._normalize_markets(payload_live())
        dnb_home = dict(pick_dnb_home(), market_id="11")
        entries = drv.pick_entries(EID, [dnb_home], book, NOW_T30, KO)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["odds"], 1.85)

    def test_pick_entries_skips_inactive_outcome(self):
        # REGRESSION (re-review finding 1): the suspended Early Goals
        # Under 1.5 (isActive 0, @4.30 in the real payload) used to
        # publish as a corroborated close. It now gets no entry.
        payload = {"markets": [
            {"id": "60180", "name": "Over/Under - Early Goals",
             "desc": "Over/Under - Early Goals",
             "specifier": "minsnr=10|total=1.5", "outcomes": [
                {"desc": "Over 1.5", "odds": 1.17, "isActive": 1},
                {"desc": "Under 1.5", "odds": 4.30, "isActive": 0}]},
        ]}
        book = drv._normalize_markets(payload)
        under = {"market": "Over/Under - Early Goals", "market_id": None,
                 "specifier": "minsnr=10|total=1.5", "outcome": "Under 1.5",
                 "market_family": "totals"}
        self.assertEqual(drv.pick_entries(EID, [under], book, NOW_T30, KO), [])
        # Its partner survives but is uncorroborated (partner absent):
        # price published, excluded from the CLV mean, never a fake CLV.
        over = dict(under, outcome="Over 1.5")
        entries = drv.pick_entries(EID, [over], book, NOW_T30, KO)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["odds"], 1.17)
        self.assertFalse(entries[0]["usable"])

    def test_pick_entries_no_identifier_resolves_nothing(self):
        # REGRESSION (re-review finding 5): a pick carrying neither
        # market_id nor market name must not resolve from the whole
        # book by insertion order.
        book = drv._normalize_markets(payload_live())
        pick = {"specifier": "", "outcome": "Home", "market_family": "1x2"}
        self.assertEqual(drv.pick_entries(EID, [pick], book, NOW_T30, KO), [])
        # The verdict's own kickoff (14:45) is earlier than the
        # fixture list's (15:00); at 14:50 the pick is already past
        # ITS kickoff and gets no entry.
        book = drv._normalize_markets(payload_live())
        pick = dict(pick_1x2_home(),
                    kickoff_wat=iso(KO - timedelta(minutes=15)))
        entries = drv.pick_entries(EID, [pick], book,
                                   NOW_T30 + timedelta(minutes=20), KO)
        self.assertEqual(entries, [])


class ResolveTest(unittest.TestCase):
    def setUp(self):
        self.run_dir = tempfile.mkdtemp(dir=TMPROOT, prefix="t30m-resolve-")
        self.addCleanup(shutil.rmtree, self.run_dir, ignore_errors=True)

    def test_resolve_returns_latest_strictly_before_kickoff(self):
        # Three snapshots: T-40 (early), T-10 (latest pre-kickoff),
        # exactly AT kickoff (must be dropped).
        write_snapshot_file(self.run_dir, KO - timedelta(minutes=40),
                            book_1x2(home=2.60))
        write_snapshot_file(self.run_dir, KO - timedelta(minutes=10),
                            book_1x2(home=2.45))
        write_snapshot_file(self.run_dir, KO, book_1x2(home=2.20))
        out = drv.resolve_closing(self.run_dir, EID, market_id="1",
                                  specifier="", outcome="Home",
                                  market_family="1x2", now=NOW_RESOLVE)
        self.assertIsNotNone(out)
        self.assertEqual(out["odds"], 2.45)
        self.assertEqual(out["retrieved_at"], iso(KO - timedelta(minutes=10)))

    def test_resolve_at_kickoff_snapshot_is_dropped(self):
        # STRICTLY-BEFORE-KICKOFF BOUNDARY: a snapshot stamped exactly
        # at kickoff is in-play, never a close.
        write_snapshot_file(self.run_dir, KO, book_1x2(home=2.20))
        out = drv.resolve_closing(self.run_dir, EID, market_id="1",
                                  specifier="", outcome="Home",
                                  market_family="1x2", now=NOW_RESOLVE)
        self.assertIsNone(out)

    def test_resolve_after_kickoff_snapshot_is_dropped(self):
        write_snapshot_file(self.run_dir, KO + timedelta(minutes=3),
                            book_1x2(home=2.20))
        out = drv.resolve_closing(self.run_dir, EID, market_id="1",
                                  specifier="", outcome="Home",
                                  market_family="1x2", now=NOW_RESOLVE)
        self.assertIsNone(out)

    def test_resolve_no_snapshots_returns_none_never_zero(self):
        # MISSED SNAPSHOT, end to end: no file at all -> None, never 0.
        out = drv.resolve_closing(self.run_dir, EID, market_id="1",
                                  specifier="", outcome="Home",
                                  market_family="1x2", now=NOW_RESOLVE)
        self.assertIsNone(out)

    def test_resolve_undated_snapshot_is_dropped(self):
        write_snapshot_file(self.run_dir, None, book_1x2(home=2.20))
        out = drv.resolve_closing(self.run_dir, EID, market_id="1",
                                  specifier="", outcome="Home",
                                  market_family="1x2", now=NOW_RESOLVE)
        self.assertIsNone(out)

    def test_resolve_future_dated_snapshot_is_dropped(self):
        # A snapshot stamped after `now` cannot be a close yet
        # (clock skew / backdated tick).
        write_snapshot_file(self.run_dir, KO - timedelta(minutes=30),
                            book_1x2(home=2.50))
        out = drv.resolve_closing(self.run_dir, EID, market_id="1",
                                  specifier="", outcome="Home",
                                  market_family="1x2",
                                  now=KO - timedelta(minutes=45))
        self.assertIsNone(out)
        out2 = drv.resolve_closing(self.run_dir, EID, market_id="1",
                                   specifier="", outcome="Home",
                                   market_family="1x2", now=NOW_RESOLVE)
        self.assertEqual(out2["odds"], 2.50)

    def test_resolve_kickoff_anchor(self):
        # External anchor (events.json): the effective kickoff is the
        # EARLIER of the anchor and the snapshot's own kickoff.
        write_snapshot_file(self.run_dir, KO - timedelta(minutes=30),
                            book_1x2(home=2.50))
        # Anchor earlier than the snapshot -> snapshot is post-kickoff.
        out = drv.resolve_closing(self.run_dir, EID, market_id="1",
                                  specifier="", outcome="Home",
                                  market_family="1x2", now=NOW_RESOLVE,
                                  kickoffs={EID: KO - timedelta(minutes=45)})
        self.assertIsNone(out)
        # Anchor later than the snapshot's own kickoff -> own kickoff governs.
        out2 = drv.resolve_closing(self.run_dir, EID, market_id="1",
                                   specifier="", outcome="Home",
                                   market_family="1x2", now=NOW_RESOLVE,
                                   kickoffs={EID: KO + timedelta(hours=1)})
        self.assertEqual(out2["odds"], 2.50)

    def test_resolve_missing_outcome_returns_none(self):
        write_snapshot_file(self.run_dir, KO - timedelta(minutes=30),
                            book_1x2())
        out = drv.resolve_closing(self.run_dir, EID, market_id="1",
                                  specifier="", outcome="Away Win",
                                  market_family="1x2", now=NOW_RESOLVE)
        self.assertIsNone(out)

    def test_resolve_latest_wins_across_sources(self):
        write_snapshot_file(self.run_dir, KO - timedelta(minutes=30),
                            book_1x2(home=2.60))
        prices_path = os.path.join(self.run_dir, "closing_prices.json")
        with open(prices_path, "w") as f:
            json.dump({"date": "2026-12-02", "source": "bookie:close",
                       "prices": {EID: [{
                           "market": "1X2", "market_id": "1", "specifier": "",
                           "outcome": "Home", "odds": 2.40,
                           "retrieved_at": iso(KO - timedelta(minutes=15)),
                           "kickoff_utc": iso(KO), "usable": True,
                           "usable_why": "corroborated"}]}}, f)
        out = drv.resolve_closing(self.run_dir, EID, market_id="1",
                                  specifier="", outcome="Home",
                                  market_family="1x2", now=NOW_RESOLVE)
        self.assertEqual(out["odds"], 2.40)  # later T-15 entry wins

    def test_resolve_closing_prices_entry_alone(self):
        prices_path = os.path.join(self.run_dir, "closing_prices.json")
        with open(prices_path, "w") as f:
            json.dump({"date": "2026-12-02", "source": "bookie:close",
                       "prices": {EID: [{
                           "market": "1X2", "market_id": "1", "specifier": "",
                           "outcome": "Home", "odds": 2.55,
                           "retrieved_at": iso(KO - timedelta(minutes=28)),
                           "kickoff_utc": iso(KO), "usable": True,
                           "usable_why": "corroborated"}]}}, f)
        out = drv.resolve_closing(self.run_dir, EID, market_id="1",
                                  specifier="", outcome="Home", now=NOW_RESOLVE)
        self.assertIsNotNone(out)
        self.assertEqual(out["odds"], 2.55)

    def test_resolve_bare_closing_prices_shape(self):
        # A closing_prices.json stored as {eventId: [...]} (no
        # "prices" wrapper) must not have its entries discarded.
        prices_path = os.path.join(self.run_dir, "closing_prices.json")
        with open(prices_path, "w") as f:
            json.dump({EID: [{
                "market": "1X2", "market_id": "1", "specifier": "",
                "outcome": "Home", "odds": 2.55,
                "retrieved_at": iso(KO - timedelta(minutes=28)),
                "kickoff_utc": iso(KO), "usable": True,
                "usable_why": "corroborated"}]}, f)
        out = drv.resolve_closing(self.run_dir, EID, market_id="1",
                                  specifier="", outcome="Home", now=NOW_RESOLVE)
        self.assertEqual(out["odds"], 2.55)

    def test_resolve_id_less_entry_via_market_name(self):
        # REGRESSION (correctness review): pick_entries writes
        # market_id None for real verdicts, so an id-filtered caller
        # could never resolve those entries. Name matching fixes it.
        prices_path = os.path.join(self.run_dir, "closing_prices.json")
        with open(prices_path, "w") as f:
            json.dump({"prices": {EID: [{
                "market": "Draw No Bet", "market_id": None, "specifier": "",
                "outcome": "Home", "odds": 1.85,
                "retrieved_at": iso(KO - timedelta(minutes=28)),
                "kickoff_utc": iso(KO), "usable": True,
                "usable_why": "corroborated"}]}}, f)
        out = drv.resolve_closing(self.run_dir, EID,
                                  market_name="Draw No Bet",
                                  specifier="", outcome="Home",
                                  market_family="draw_no_bet", now=NOW_RESOLVE)
        self.assertEqual(out["odds"], 1.85)
        # Id-only caller cannot match an entry that carries no id.
        out2 = drv.resolve_closing(self.run_dir, EID, market_id="11",
                                   specifier="", outcome="Home",
                                   market_family="draw_no_bet", now=NOW_RESOLVE)
        self.assertIsNone(out2)

    def test_entry_matches_requires_identifier(self):
        # REGRESSION (re-review finding 3): a caller supplying
        # neither market_id nor market_name used to match every
        # market on (specifier, outcome) alone -- a 1X2 query could
        # be answered with the DNB price (latest-seen wins).
        entry = {"market": "1X2", "market_id": "1", "specifier": "",
                 "outcome": "Home"}
        self.assertFalse(drv._entry_matches(entry, None, None, "", "Home"))
        self.assertTrue(drv._entry_matches(entry, "1", None, "", "Home"))
        self.assertTrue(drv._entry_matches(entry, None, "1X2", "", "Home"))

    def test_resolve_corrupt_documents_degrade_to_none(self):
        # A corrupt file or entry is "no close", never a crash.
        snap_dir = os.path.join(self.run_dir, "closing_snapshots")
        os.makedirs(snap_dir, exist_ok=True)
        with open(os.path.join(snap_dir, "snapshot_bad.json"), "w") as f:
            json.dump([{"eventId": EID}], f)  # top-level list, not dict
        with open(os.path.join(snap_dir, "snapshot_bad2.json"), "w") as f:
            json.dump({"snapshots": {"not": "a list"}}, f)
        with open(os.path.join(snap_dir, "snapshot_bad3.json"), "w") as f:
            json.dump({"snapshots": ["not a dict"]}, f)
        prices_path = os.path.join(self.run_dir, "closing_prices.json")
        with open(prices_path, "w") as f:
            json.dump([{"eventId": EID}], f)  # top-level list
        out = drv.resolve_closing(self.run_dir, EID, market_id="1",
                                  specifier="", outcome="Home",
                                  market_family="1x2", now=NOW_RESOLVE)
        self.assertIsNone(out)

    def test_resolve_corrupt_odds_are_rejected(self):
        prices_path = os.path.join(self.run_dir, "closing_prices.json")
        for bad_odds in ("2.50", 0, -1.5):
            with open(prices_path, "w") as f:
                json.dump({"prices": {EID: [{
                    "market": "1X2", "market_id": "1", "specifier": "",
                    "outcome": "Home", "odds": bad_odds,
                    "retrieved_at": iso(KO - timedelta(minutes=28)),
                    "kickoff_utc": iso(KO), "usable": True,
                    "usable_why": "corroborated"}]}}, f)
            out = drv.resolve_closing(self.run_dir, EID, market_id="1",
                                      specifier="", outcome="Home",
                                      now=NOW_RESOLVE)
            self.assertIsNone(out, f"odds={bad_odds!r}")
        with open(prices_path, "w") as f:
            f.write('{"prices": {"%s": [{"market": "1X2", "market_id": "1", '
                    '"specifier": "", "outcome": "Home", "odds": Infinity, '
                    '"retrieved_at": "%s", "kickoff_utc": "%s"}]}}'
                    % (EID, iso(KO - timedelta(minutes=28)), iso(KO)))
        out = drv.resolve_closing(self.run_dir, EID, market_id="1",
                                  specifier="", outcome="Home", now=NOW_RESOLVE)
        self.assertIsNone(out)


class MergeTest(unittest.TestCase):
    def _entry(self, odds, seen, market="1X2", market_id="1", outcome="Home",
               specifier=""):
        return {"market": market, "market_id": market_id,
                "specifier": specifier, "outcome": outcome, "odds": odds,
                "retrieved_at": iso(seen), "kickoff_utc": iso(KO)}

    def test_merge_keeps_latest_pre_kickoff_drops_in_play(self):
        existing = {}
        early = [self._entry(2.60, KO - timedelta(minutes=32))]
        merged, kept = drv.merge_closing_prices(existing, EID, early)
        self.assertEqual(kept, 1)
        late = [self._entry(2.45, KO - timedelta(minutes=10))]
        merged, kept = drv.merge_closing_prices(merged, EID, late)
        self.assertEqual(kept, 1)
        self.assertEqual(len(merged[EID]), 1)
        self.assertEqual(merged[EID][0]["odds"], 2.45)
        in_play = [self._entry(2.20, KO)]
        merged, kept = drv.merge_closing_prices(merged, EID, in_play)
        self.assertEqual(kept, 0)
        self.assertEqual(merged[EID][0]["odds"], 2.45)  # at-kickoff ignored

    def test_merge_replaces_undated_existing(self):
        existing = {EID: [dict(self._entry(2.60, KO - timedelta(minutes=32)),
                               retrieved_at=None)]}
        new = [self._entry(2.45, KO - timedelta(minutes=10))]
        merged, kept = drv.merge_closing_prices(existing, EID, new)
        self.assertEqual(kept, 1)
        self.assertEqual(len(merged[EID]), 1)
        self.assertEqual(merged[EID][0]["odds"], 2.45)

    def test_merge_newer_entry_never_overwritten_by_older(self):
        existing = {EID: [self._entry(2.45, KO - timedelta(minutes=10))]}
        older = [self._entry(2.60, KO - timedelta(minutes=32))]
        merged, kept = drv.merge_closing_prices(existing, EID, older)
        self.assertEqual(kept, 0)
        self.assertEqual(merged[EID][0]["odds"], 2.45)

    def test_merge_purges_poisoned_preexisting_entry(self):
        # REGRESSION (correctness review): a pre-existing at-kickoff
        # entry used to block a legitimate pre-kickoff entry forever.
        existing = {EID: [self._entry(2.20, KO)]}  # at kickoff: poisoned
        new = [self._entry(2.45, KO - timedelta(minutes=10))]
        merged, kept = drv.merge_closing_prices(existing, EID, new)
        self.assertEqual(kept, 1)
        self.assertEqual(len(merged[EID]), 1)
        self.assertEqual(merged[EID][0]["odds"], 2.45)

    def test_merge_dedupes_preexisting_duplicates(self):
        existing = {EID: [self._entry(2.60, KO - timedelta(minutes=32)),
                          self._entry(2.45, KO - timedelta(minutes=10))]}
        merged, kept = drv.merge_closing_prices(existing, EID, [])
        self.assertEqual(kept, 0)
        self.assertEqual(len(merged[EID]), 1)
        self.assertEqual(merged[EID][0]["odds"], 2.45)

    def test_merge_keeps_e3_shaped_entries_apart(self):
        # REGRESSION (re-review finding 2): E3 entries carry ONLY
        # market_id (no market, no family). Under the old key they
        # collapsed to ('', '', 'Home') and a merge deleted the DNB
        # close. The "id:<market_id>" fallback keeps them apart.
        existing = {EID: [
            {"market_id": "1", "specifier": "", "outcome": "Home",
             "odds": 2.50, "retrieved_at": iso(KO - timedelta(minutes=30)),
             "kickoff_utc": iso(KO)},
            {"market_id": "11", "specifier": "", "outcome": "Home",
             "odds": 1.85, "retrieved_at": iso(KO - timedelta(minutes=30)),
             "kickoff_utc": iso(KO)}]}
        merged, kept = drv.merge_closing_prices(existing, EID, [])
        self.assertEqual(kept, 0)
        self.assertEqual(len(merged[EID]), 2)
        self.assertEqual(sorted(e["odds"] for e in merged[EID]), [1.85, 2.50])

    def test_merge_t30m_entry_beside_e3_entry_no_dedupe(self):
        # Documented interop gap: a named T30M entry and an id-only
        # E3 entry for the same pick do NOT dedupe (different keys).
        # Both survive; resolution picks the latest, so the close
        # stays correct. Full dedupe needs E3 to write market names.
        existing = {EID: [
            {"market_id": "1", "specifier": "", "outcome": "Home",
             "odds": 2.50, "retrieved_at": iso(KO - timedelta(minutes=30)),
             "kickoff_utc": iso(KO)}]}
        new = [self._entry(2.45, KO - timedelta(minutes=10))]
        merged, kept = drv.merge_closing_prices(existing, EID, new)
        self.assertEqual(kept, 1)
        self.assertEqual(len(merged[EID]), 2)
        self.assertEqual(sorted(e["odds"] for e in merged[EID]), [2.45, 2.50])
        # REGRESSION (correctness review): same event, same outcome,
        # no market_id on either -- the market name keeps them apart.
        existing = {}
        both = [dict(self._entry(2.50, KO - timedelta(minutes=30))),
                dict(self._entry(1.85, KO - timedelta(minutes=30)),
                     market="Draw No Bet", market_id=None)]
        merged, kept = drv.merge_closing_prices(existing, EID, both)
        self.assertEqual(kept, 2)
        self.assertEqual(len(merged[EID]), 2)
        by_market = {e["market"]: e["odds"] for e in merged[EID]}
        self.assertEqual(by_market, {"1X2": 2.50, "Draw No Bet": 1.85})


class RunTest(unittest.TestCase):
    def setUp(self):
        self.run_dir = tempfile.mkdtemp(dir=TMPROOT, prefix="t30m-run-")
        self.addCleanup(shutil.rmtree, self.run_dir, ignore_errors=True)

    def _fetch(self, eid):
        # Payload identity: the fetched eventId must match the request.
        return dict(payload_live(), eventId=eid)

    def _write(self, name, doc):
        path = os.path.join(self.run_dir, name)
        with open(path, "w") as f:
            json.dump(doc, f)
        return path

    def _fixtures(self):
        return [{"eventId": EID, "kickoff_wat": iso(KO)},
                {"eventId": "sr:match:87654321", "kickoff_wat": iso(KO)}]

    def test_run_writes_snapshot_file_and_merges_prices(self):
        fx_path = self._write("events.json", self._fixtures())
        vd_path = self._write("verdicts.json", [dict(pick_1x2_home(),
                                                     eventId=EID, verdict="SELECTION",
                                                     kickoff_wat=iso(KO), odds=2.5)])
        summary, n_events, n_entries, n_snaps = drv.run(
            self.run_dir, fx_path, [vd_path], NOW_T30,
            fetch=self._fetch, clock=lambda: NOW_T30)
        self.assertEqual(summary["status"], "ok")
        self.assertEqual(n_events, 2)
        self.assertEqual(n_snaps, 2)
        self.assertEqual(n_entries, 1)
        snap_files = os.listdir(os.path.join(self.run_dir, "closing_snapshots"))
        self.assertEqual(len(snap_files), 1)
        self.assertTrue(snap_files[0].startswith("snapshot_20261202T143000"))
        with open(os.path.join(self.run_dir, "closing_prices.json")) as f:
            doc = json.load(f)
        self.assertEqual(doc["prices"][EID][0]["odds"], 2.5)
        # Resolver reads back what the tick wrote.
        out = drv.resolve_closing(self.run_dir, EID, market_id="1",
                                  specifier="", outcome="Home",
                                  market_family="1x2", now=NOW_RESOLVE)
        self.assertIsNotNone(out)
        self.assertEqual(out["odds"], 2.5)

    def test_run_live_shape_two_picks_one_event(self):
        # END-TO-END proof of the correctness-review fixes: a
        # specifier pick + a DNB pick on one event, both market_id-less.
        fx_path = self._write("events.json", [self._fixtures()[0]])
        vd_path = self._write("verdicts.json", [
            dict(pick_ou25_over(), eventId=EID, verdict="SELECTION",
                 kickoff_wat=iso(KO)),
            dict(pick_dnb_home(), eventId=EID, verdict="SELECTION",
                 kickoff_wat=iso(KO))])
        summary, _, n_entries, n_snaps = drv.run(
            self.run_dir, fx_path, [vd_path], NOW_T30,
            fetch=self._fetch, clock=lambda: NOW_T30)
        self.assertEqual(summary["status"], "ok")
        self.assertEqual(n_snaps, 1)
        self.assertEqual(n_entries, 2)
        with open(os.path.join(self.run_dir, "closing_prices.json")) as f:
            doc = json.load(f)
        by_market = {e["market"]: e["odds"] for e in doc["prices"][EID]}
        self.assertEqual(by_market, {"Over/Under": 1.63, "Draw No Bet": 1.85})
        out = drv.resolve_closing(self.run_dir, EID,
                                  market_name="Over/Under",
                                  specifier="total=2.5", outcome="Over 2.5",
                                  market_family="totals", now=NOW_RESOLVE)
        self.assertEqual(out["odds"], 1.63)

    def test_run_dry_run_writes_nothing(self):
        fx_path = self._write("events.json", self._fixtures())
        summary, _, _, _ = drv.run(
            self.run_dir, fx_path, [], NOW_T30, dry_run=True,
            fetch=self._fetch, clock=lambda: NOW_T30)
        self.assertEqual(summary["status"], "dry_run")
        self.assertFalse(os.path.exists(os.path.join(self.run_dir, "closing_snapshots")))
        self.assertFalse(os.path.exists(os.path.join(self.run_dir, "closing_prices.json")))

    def test_run_missing_fixtures_file_exits_quietly(self):
        summary, n_events, n_entries, n_snaps = drv.run(
            self.run_dir, os.path.join(self.run_dir, "events.json"), [],
            NOW_T30, fetch=self._fetch)
        self.assertEqual(summary["status"], "no_fixtures")
        self.assertEqual((n_events, n_entries, n_snaps), (0, 0, 0))

    def test_run_corrupt_fixtures_file_exits_quietly(self):
        fx_path = os.path.join(self.run_dir, "events.json")
        with open(fx_path, "w") as f:
            f.write("{not json")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            summary, _, _, n_snaps = drv.run(
                self.run_dir, fx_path, [], NOW_T30,
                fetch=self._fetch)
        self.assertEqual(summary["status"], "nothing_captured")
        self.assertEqual(n_snaps, 0)
        self.assertIn("WARNING", err.getvalue())

    def test_run_missed_fixture_writes_no_snapshot_for_it(self):
        fx_path = self._write("events.json", self._fixtures())

        def flaky(eid):
            return payload_live() if eid == EID else None

        summary, _, _, n_snaps = drv.run(
            self.run_dir, fx_path, [], NOW_T30, fetch=flaky, clock=lambda: NOW_T30)
        self.assertEqual(n_snaps, 1)
        with open(os.path.join(self.run_dir, "closing_snapshots",
                               os.listdir(os.path.join(self.run_dir, "closing_snapshots"))[0])) as f:
            doc = json.load(f)
        self.assertEqual([s["eventId"] for s in doc["snapshots"]], [EID])

    def test_run_no_verdicts_writes_snapshots_only(self):
        fx_path = self._write("events.json", self._fixtures())
        summary, _, n_entries, n_snaps = drv.run(
            self.run_dir, fx_path, [], NOW_T30,
            fetch=self._fetch, clock=lambda: NOW_T30)
        self.assertEqual(summary["status"], "ok")
        self.assertEqual(n_entries, 0)
        self.assertEqual(n_snaps, 2)
        self.assertFalse(os.path.exists(os.path.join(self.run_dir, "closing_prices.json")))

    def test_run_entry_count_counts_merged_only(self):
        # A later entry already sits in closing_prices.json; the
        # tick's earlier entry loses the merge and must not be counted.
        fx_path = self._write("events.json", [self._fixtures()[0]])
        vd_path = self._write("verdicts.json", [dict(pick_1x2_home(),
                                                     eventId=EID, verdict="SELECTION",
                                                     kickoff_wat=iso(KO), odds=2.5)])
        prices_path = os.path.join(self.run_dir, "closing_prices.json")
        with open(prices_path, "w") as f:
            json.dump({"prices": {EID: [{
                "market": "1X2", "market_id": "1", "specifier": "",
                "outcome": "Home", "odds": 2.45,
                "retrieved_at": iso(KO - timedelta(minutes=10)),
                "kickoff_utc": iso(KO), "usable": True,
                "usable_why": "corroborated"}]}}, f)
        summary, _, n_entries, n_snaps = drv.run(
            self.run_dir, fx_path, [vd_path], NOW_T30,
            fetch=self._fetch, clock=lambda: NOW_T30)
        self.assertEqual(n_entries, 0)
        with open(prices_path) as f:
            doc = json.load(f)
        self.assertEqual(doc["prices"][EID][0]["odds"], 2.45)

    def test_run_deadline_stops_new_fixtures(self):
        fx_path = self._write("events.json", self._fixtures())
        summary, _, _, n_snaps = drv.run(
            self.run_dir, fx_path, [], NOW_T30, deadline_s=0,
            fetch=self._fetch)
        self.assertEqual(n_snaps, 0)
        self.assertEqual(summary["status"], "nothing_captured")

    def test_run_purges_poison_without_new_entries(self):
        # REGRESSION (re-review finding 4): the purge used to exist
        # only in merge_closing_prices' return value -- a tick with
        # snapshots but no verdicts left the poison entry on disk.
        fx_path = self._write("events.json", [self._fixtures()[0]])
        prices_path = os.path.join(self.run_dir, "closing_prices.json")
        with open(prices_path, "w") as f:
            json.dump({"prices": {EID: [{
                "market": "1X2", "market_id": "1", "specifier": "",
                "outcome": "Home", "odds": 2.20,
                "retrieved_at": iso(KO), "kickoff_utc": iso(KO),
                "usable": True, "usable_why": "corroborated"}]}}, f)
        summary, _, n_entries, n_snaps = drv.run(
            self.run_dir, fx_path, [], NOW_T30, fetch=self._fetch, clock=lambda: NOW_T30)
        self.assertEqual(summary["status"], "ok")
        self.assertEqual(n_snaps, 1)
        self.assertEqual(n_entries, 0)
        with open(prices_path) as f:
            doc = json.load(f)
        self.assertEqual(doc["prices"], {})

    def test_run_snapshot_filenames_unique_across_identical_now(self):
        # REGRESSION (re-review finding 6): two ticks with the same
        # --now used to overwrite each other's snapshot file.
        fx_path = self._write("events.json", [self._fixtures()[0]])
        drv.run(self.run_dir, fx_path, [], NOW_T30, fetch=self._fetch, clock=lambda: NOW_T30)
        drv.run(self.run_dir, fx_path, [], NOW_T30, fetch=self._fetch, clock=lambda: NOW_T30)
        snap_files = os.listdir(os.path.join(self.run_dir, "closing_snapshots"))
        self.assertEqual(len(snap_files), 2)
        self.assertEqual(len(set(snap_files)), 2)

    def test_cli_resolve_mode_prints_quote_or_null(self):
        write_snapshot_file(self.run_dir, KO - timedelta(minutes=30),
                            book_1x2(home=2.50))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = drv.main(["--run-dir", self.run_dir, "--resolve", EID,
                           "--market-id", "1", "--specifier", "",
                           "--outcome", "Home", "--market-family", "1x2",
                           "--now", iso(NOW_RESOLVE)])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(buf.getvalue())["odds"], 2.50)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = drv.main(["--run-dir", self.run_dir, "--resolve",
                           "sr:match:00000000", "--market-id", "1",
                           "--outcome", "Home", "--market-family", "1x2",
                           "--now", iso(NOW_RESOLVE)])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(buf.getvalue()), None)

    def test_cli_resolve_mode_requires_market_identifier(self):
        # REGRESSION (re-review finding 3): --resolve without
        # --market-id or --market-name is a usage error, exit 2.
        rc = drv.main(["--run-dir", self.run_dir, "--resolve", EID,
                       "--outcome", "Home"])
        self.assertEqual(rc, 2)
        fx_path = self._write("events.json", self._fixtures())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), \
                mock.patch.object(drv, "fetch_event_5",
                                  side_effect=self._fetch):
            rc = drv.main(["--run-dir", self.run_dir, "--fixtures", fx_path,
                           "--now", iso(NOW_T30), "--dry-run"])
        self.assertEqual(rc, 0)
        self.assertIn("2 snapshots", buf.getvalue())
        self.assertFalse(os.path.exists(os.path.join(self.run_dir, "closing_snapshots")))

    def test_cli_tick_lock_held_exits_quietly(self):
        fx_path = self._write("events.json", self._fixtures())
        lock_path = os.path.join(self.run_dir, drv.LOCKFILE_NAME)
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = drv.main(["--run-dir", self.run_dir, "--fixtures", fx_path,
                               "--now", iso(NOW_T30)])
            self.assertEqual(rc, 0)
            self.assertIn("holds the lock", buf.getvalue())
            self.assertFalse(os.path.exists(os.path.join(self.run_dir, "closing_snapshots")))
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)

    def test_cli_now_validation(self):
        # Naive --now (no timezone) is a usage error, exit 2.
        rc = drv.main(["--run-dir", self.run_dir,
                       "--now", "2026-12-02T14:30:00"])
        self.assertEqual(rc, 2)
        rc = drv.main(["--run-dir", self.run_dir, "--now", "not-a-date"])
        self.assertEqual(rc, 2)
        # Far-future --now warns on stderr but still runs.
        fx_path = self._write("events.json", self._fixtures())
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = drv.main(["--run-dir", self.run_dir, "--fixtures", fx_path,
                           "--now", "2027-06-01T00:00:00Z", "--dry-run"])
        self.assertEqual(rc, 0)
        self.assertIn("WARNING", err.getvalue())


if __name__ == "__main__":
    unittest.main(verbosity=2)
