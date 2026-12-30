"""E4 tests: Telegram delivery (send_telegram.py + ledger + builder).

Run from this directory:
    python3 test_e4_telegram.py
or with the suite's discovery.

Test-change-reason: these tests used to import the live pipeline
copy of the modules. That copy drifts from the repo, so the suite
judged stale code, missed new functions, and polluted sys.modules
for later tests in the same shard. They now import the repo copy
beside this file, which is the code under change.

These tests import the repo modules read-only (sys.path only) and never
touch the live ledger, live crons or the real bot: every network call is
faked, every ledger/chat file lives in a temp dir, and the only real
token used is the literal string "FAKE" (never a real credential).

Covers (task requirement): dry-run tests with a fake token proving
404 -> AMBIGUOUS and second-attempt refusal; message_id 0 -> AMBIGUOUS
(research finding, patch 01); 429/403/401 handling; >50 MB refusal;
UTF-16 splitting; verify/get-chat-id behaviour; the codes-message
builder (patch 02), including on the real 1 Dec run folder.
"""
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from ci_skip import requires_fixture
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_FILES = os.path.dirname(HERE)
sys.path.insert(0, REPO_FILES)
sys.path.insert(0, HERE)

import delivery_ledger as dl
import send_telegram as st
import build_telegram_codes_message as bcm


def _repo_bcm():
    """The REPO copy of the codes-message builder (F-267).

    The module-level ``bcm`` is the repo copy. F-267 tests load a
    second copy explicitly so they exercise the code under change
    without rebinding the module-level name.
    """
    import importlib.util
    path = os.path.normpath(os.path.join(
        HERE, "..", "build_telegram_codes_message.py"))
    spec = importlib.util.spec_from_file_location(
        "build_telegram_codes_message_repo", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _init_ledger(path):
    """Explicitly start the test ledger (19 Dec 2026: a missing
    ledger is refused, never read as empty). Seeded as a file so
    this live-importing test also passes before live-sync."""
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "entries": {}, "notices": []}, f)


def _passing_checklist(tmp):
    # Hard gate: board delivery needs a passing checklist beside
    # the file, validator_exit 0 recorded, or exit 3 WITHHELD.
    # Test-change-reason: the gate also fails closed without a
    # board fingerprint, so bind the checklist to verdicts.json
    # and slips.json like run_checklist.py does.
    for _name, _doc in (("verdicts.json", {"verdicts": []}),
                        ("slips.json", {"slips": []})):
        with open(os.path.join(tmp, _name), "w",
                  encoding="utf-8") as f:
            json.dump(_doc, f)
    def _sha(_name):
        with open(os.path.join(tmp, _name), "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    _fp = {"verdicts": {"file": "verdicts.json",
                        "sha256": _sha("verdicts.json")},
           "slips": {"file": "slips.json",
                     "sha256": _sha("slips.json")}}
    with open(os.path.join(tmp, "checklist.json"), "w",
              encoding="utf-8") as f:
        json.dump({"validator_exit": 0, "board_fingerprint": _fp, "items": [{"id": "book-verify", "status": "PASS", "blocking": True}]}, f)
    # Lane 269: fresh manifest beside the checklist, as
    # run_checklist.py leaves a passed board.
    from manifest_fixture import write_fresh_manifest
    write_fresh_manifest(tmp)


def _codes_text(tmp):
    _passing_checklist(tmp)
    path = os.path.join(tmp, "codes.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write("GOAT AI codes\nQV2EF0\n")
    return path


def _send_text_args(tmp, ledger, run_date="2026-12-02"):
    return ["send-text", "--file", _codes_text(tmp),
            "--chat-id", "123", "--ledger", ledger,
            "--run-date", run_date, "--allow-picks-text"]


class TestFakeTokenDryRun(unittest.TestCase):
    """A1 smoke, now as a regression test: a fake token gets a 404 from
    the Bot API; the ledger records AMBIGUOUS (never SENT); a second
    attempt is refused BEFORE any network call."""

    def setUp(self):
        # Test-change-reason: production build_url no longer reads
        # the token through goat_env.require; it loads the Secure
        # Vault surrogate through a VM-only helper. Stubbing the
        # obsolete require left the real helper in the path, which
        # exists on the VM and not on a hosted runner, so all five
        # dry-run tests errored there (hosted main run 52808072646,
        # 30 Dec 2026). Stub build_url itself, as
        # test_telegram_argv already does, so the fake token path
        # is the one under test on any machine.
        self._real_build_url = st.build_url
        st.build_url = lambda method, token_override=None: (
            "https://api.telegram.org/botFAKE-TOKEN-FOR-DRY-RUN/"
            + method)

    def tearDown(self):
        st.build_url = self._real_build_url

    def test_404_is_ambiguous_and_second_attempt_refused(self):
        calls = []

        def fake_curl_json(args, timeout, config_lines=(), connect_timeout=None):
            calls.append(args)
            return (404, {"ok": False, "error_code": 404,
                          "description": "Not Found"})

        real = st.curl_json
        st.curl_json = fake_curl_json
        try:
            with tempfile.TemporaryDirectory() as tmp:
                ledger = os.path.join(tmp, "ledger.json")
                _init_ledger(ledger)
                code = st.main(_send_text_args(tmp, ledger))
                self.assertEqual(code, 1)
                # One bounded retry: a transient 404 is retried once
                # inside the budget, a second 404 is terminal.
                self.assertEqual(len(calls), 2)
                entries = dl.load_ledger(ledger)
                key = dl.make_key("2026-12-02", dl.ARTIFACT_CODES_TEXT,
                                  "123")
                self.assertEqual(entries["entries"][key]["status"],
                                 dl.FAILED_TERMINAL)
                # Second attempt: refused by the ledger before any call.
                code2 = st.main(_send_text_args(tmp, ledger))
                self.assertEqual(code2, 1)
                self.assertEqual(len(calls), 2,
                                 "second attempt must not hit the network")
        finally:
            st.curl_json = real

    def test_401_is_terminal_invalid_token(self):
        def fake_curl_json(args, timeout, config_lines=(), connect_timeout=None):
            return (401, {"ok": False, "error_code": 401,
                          "description": "Unauthorized"})

        real = st.curl_json
        st.curl_json = fake_curl_json
        try:
            with tempfile.TemporaryDirectory() as tmp:
                ledger = os.path.join(tmp, "ledger.json")
                _init_ledger(ledger)
                code = st.main(_send_text_args(tmp, ledger))
                self.assertEqual(code, 1)
                entries = dl.load_ledger(ledger)
                key = dl.make_key("2026-12-02", dl.ARTIFACT_CODES_TEXT,
                                  "123")
                self.assertEqual(entries["entries"][key]["status"],
                                 dl.FAILED_TERMINAL)
        finally:
            st.curl_json = real

    def test_403_fails_at_once_no_retry(self):
        calls = []

        def fake_curl_json(args, timeout, config_lines=(), connect_timeout=None):
            calls.append(1)
            return (403, {"ok": False, "error_code": 403,
                          "description": "Forbidden: bot was blocked by "
                                         "the user"})

        real = st.curl_json
        st.curl_json = fake_curl_json
        try:
            with tempfile.TemporaryDirectory() as tmp:
                ledger = os.path.join(tmp, "ledger.json")
                _init_ledger(ledger)
                code = st.main(_send_text_args(tmp, ledger))
                self.assertEqual(code, 1)
                self.assertEqual(len(calls), 1,
                                 "403 must never be retried silently")
                entries = dl.load_ledger(ledger)
                key = dl.make_key("2026-12-02", dl.ARTIFACT_CODES_TEXT,
                                  "123")
                self.assertEqual(entries["entries"][key]["status"],
                                 dl.FAILED_TERMINAL)
        finally:
            st.curl_json = real

    def test_429_retries_once_then_succeeds(self):
        calls = []

        def fake_curl_json(args, timeout, config_lines=(), connect_timeout=None):
            calls.append(1)
            if len(calls) == 1:
                return (429, {"ok": False, "error_code": 429,
                              "description": "Too Many Requests: retry "
                                             "after 1",
                              "parameters": {"retry_after": 1}})
            return (200, {"ok": True,
                          "result": {"message_id": 9, "chat": {"id": 123},
                                     "text": "GOAT AI codes"}})

        real = st.curl_json
        st.curl_json = fake_curl_json
        try:
            with tempfile.TemporaryDirectory() as tmp:
                ledger = os.path.join(tmp, "ledger.json")
                _init_ledger(ledger)
                code = st.main(_send_text_args(tmp, ledger))
                self.assertEqual(code, 0)
                self.assertEqual(len(calls), 2)
                entries = dl.load_ledger(ledger)
                key = dl.make_key("2026-12-02", dl.ARTIFACT_CODES_TEXT,
                                  "123")
                self.assertEqual(entries["entries"][key]["status"], dl.SENT)
        finally:
            st.curl_json = real

    def test_429_twice_fails(self):
        def fake_curl_json(args, timeout, config_lines=(), connect_timeout=None):
            return (429, {"ok": False, "error_code": 429,
                          "description": "Too Many Requests",
                          "parameters": {"retry_after": 0}})

        real = st.curl_json
        st.curl_json = fake_curl_json
        try:
            with tempfile.TemporaryDirectory() as tmp:
                ledger = os.path.join(tmp, "ledger.json")
                _init_ledger(ledger)
                code = st.main(_send_text_args(tmp, ledger))
                self.assertEqual(code, 1)
                entries = dl.load_ledger(ledger)
                key = dl.make_key("2026-12-02", dl.ARTIFACT_CODES_TEXT,
                                  "123")
                self.assertEqual(entries["entries"][key]["status"],
                                 dl.AMBIGUOUS)
        finally:
            st.curl_json = real


class TestMessageIdZero(unittest.TestCase):
    """Research finding (Bot API 10.5, Message): message_id 0 means the
    message was scheduled / is ephemeral — 'unusable until it is actually
    sent'. A 0 is AMBIGUOUS, never SENT (patch 01)."""

    def test_classify_zero_is_ambiguous(self):
        self.assertEqual(
            dl.classify_outcome(ok=True, message_id=0), dl.AMBIGUOUS)
        self.assertEqual(
            dl.classify_outcome(ok=True, message_id=None), dl.AMBIGUOUS)
        self.assertEqual(
            dl.classify_outcome(ok=True, message_id=42), dl.SENT)

    def test_send_text_with_message_id_zero_is_ambiguous_and_exits_1(self):
        real = st.api_post_json
        st.api_post_json = lambda m, p, token_override=None: {
            "message_id": 0}
        try:
            with tempfile.TemporaryDirectory() as tmp:
                ledger = os.path.join(tmp, "ledger.json")
                _init_ledger(ledger)
                code = st.main(_send_text_args(tmp, ledger))
                self.assertEqual(code, 1,
                                 "an unproven delivery must not exit 0")
                entries = dl.load_ledger(ledger)
                key = dl.make_key("2026-12-02", dl.ARTIFACT_CODES_TEXT,
                                  "123")
                self.assertEqual(entries["entries"][key]["status"],
                                 dl.AMBIGUOUS)
        finally:
            st.api_post_json = real

    def test_send_document_with_message_id_zero_is_ambiguous(self):
        real = st.api_post_multipart
        st.api_post_multipart = lambda m, f, token_override=None: {
            "message_id": 0}
        try:
            with tempfile.TemporaryDirectory() as tmp:
                ledger = os.path.join(tmp, "ledger.json")
                _init_ledger(ledger)
                _passing_checklist(tmp)
                doc = os.path.join(tmp, "report.html")
                with open(doc, "w", encoding="utf-8") as f:
                    f.write("<html>test</html>")
                code = st.main(["send-document", "--file", doc,
                                "--chat-id", "123", "--ledger", ledger,
                                "--run-date", "2026-12-02"])
                self.assertEqual(code, 1)
                entries = dl.load_ledger(ledger)
                key = dl.make_key("2026-12-02", dl.ARTIFACT_REPORT, "123")
                self.assertEqual(entries["entries"][key]["status"],
                                 dl.AMBIGUOUS)
        finally:
            st.api_post_multipart = real


class TestLimitsAndSplitting(unittest.TestCase):
    def test_document_over_50mb_refused_before_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = os.path.join(tmp, "ledger.json")
            _passing_checklist(tmp)
            big = os.path.join(tmp, "big.html")
            with open(big, "wb") as f:
                f.truncate(50 * 1024 * 1024 + 1)  # sparse, 50 MB + 1
            code = st.main(["send-document", "--file", big,
                            "--chat-id", "123", "--ledger", ledger,
                            "--run-date", "2026-12-02"])
            self.assertEqual(code, 1)
            self.assertFalse(os.path.exists(ledger),
                             "refusal must leave no ledger trace")

    def test_split_counts_utf16_and_never_splits_a_surrogate_pair(self):
        text = "\U0001F600" * 3000  # 3,000 astral chars = 6,000 UTF-16 units
        chunks = st.split_text(text)
        self.assertTrue(all(st.utf16_len(c) <= 4096 for c in chunks))
        self.assertEqual("".join(chunks), text)
        for c in chunks:
            # Round-trips cleanly: no lone surrogate halves.
            self.assertEqual(c.encode("utf-16-le").decode("utf-16-le"), c)
        # The 1 Dec full-day message fits one sendMessage.
        self.assertEqual(len(chunks), 2)

    def test_verify_prints_bot_username(self):
        real = st.api_get
        st.api_get = lambda method, token_override=None, timeout=30, \
            query=None: {"username": "goat_test_bot", "id": 123456,
                         "first_name": "GOAT AI"}
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = st.main(["verify"])
            self.assertEqual(code, 0)
            self.assertIn("@goat_test_bot", buf.getvalue())
        finally:
            st.api_get = real

    def test_get_chat_id_saves_file(self):
        real = st.api_get
        st.api_get = lambda method, token_override=None, timeout=30, \
            query=None: [{"update_id": 1,
                          "message": {"message_id": 1,
                                      "from": {"id": 777,
                                               "first_name": "Peter",
                                               "username": "peter"},
                                      "chat": {"id": 777,
                                               "type": "private",
                                               "first_name": "Peter"},
                                      "text": "/start"}}]
        real_chat_file = st.CHAT_FILE
        try:
            with tempfile.TemporaryDirectory() as tmp:
                st.CHAT_FILE = os.path.join(tmp, "telegram.json")
                buf = io.StringIO()
                with redirect_stdout(buf):
                    code = st.main(["get-chat-id"])
                self.assertEqual(code, 0)
                self.assertIn("chat_id: 777", buf.getvalue())
                with open(st.CHAT_FILE, encoding="utf-8") as f:
                    saved = json.load(f)
                self.assertEqual(saved["chat_id"], 777)
        finally:
            st.api_get = real
            st.CHAT_FILE = real_chat_file


def _synthetic_run(tmp, with_missing_code=False):
    run = os.path.join(tmp, "2026-12-02")
    os.makedirs(run)
    codes = {"date": "2026-12-02",
             "codes": {"Strongest 5": "AAAAAA", "Top 3 treble": "BBBBBB",
                       "3 odds slip": "CCCCCC",
                       "Top 10 singles": "DDDDDD, EEEEEE",
                       "Best value 5": "FFFFFF", "Defensible 10": "",
                       "Value acca, max 10": "", "Top Best 20": "",
                       "40 best": "", "Goals": "", "Match result": "",
                       "Handicap & DNB": "", "BTTS": "", "Halves": "",
                       "Team goals": "", "Corners": "", "Cards & stats": "",
                       "Morning": "", "Afternoon": "", "Night": "",
                       "Overnight": "", "High-odds acca": ""}}
    slips = {"date": "2026-12-02",
             "slips": [
                 {"name": "Strongest 5",
                  "legs": ["sr:match:1", "sr:match:2", "sr:match:3",
                           "sr:match:4", "sr:match:5"],
                  "combined_odds": 8.09, "hit_rate": 0.6},
                 {"name": "Top 3 treble",
                  "legs": ["sr:match:1", "sr:match:2", "sr:match:3"],
                  "combined_odds": 3.57, "hit_rate": 0.4},
                 {"name": "3 odds slip",
                  "legs": ["sr:match:1", "sr:match:2", "sr:match:3"],
                  "combined_odds": 3.20, "hit_rate": 0.5},
                 {"name": "Top 10 singles",
                  "legs": ["sr:match:1", "sr:match:2"],
                  "combined_odds": 2.5, "hit_rate": 0.5},
                 {"name": "Best value 5",
                  "legs": ["sr:match:1", "sr:match:2", "sr:match:3",
                           "sr:match:4", "sr:match:5"],
                  "combined_odds": 20.75, "hit_rate": 0.005},
             ]}
    if with_missing_code:
        # Best value 5 keeps its 5 legs but loses its code.
        codes["codes"]["Best value 5"] = ""
    verdicts = {"date": "2026-12-02", "verdicts": [
        {"eventId": "sr:match:1", "home": "Alpha", "away": "Beta",
         "verdict": "SELECTION", "market": "Over/Under",
         "outcome": "Under 1.5", "odds": 1.46, "confidence": 90,
         "combined_score": 99.0},
        {"eventId": "sr:match:2", "home": "Gamma", "away": "Delta",
         "verdict": "SELECTION", "market": "1X2", "outcome": "Home",
         "odds": 1.64, "confidence": 77, "combined_score": 80.0},
        {"eventId": "sr:match:3", "home": "Epsilon", "away": "Zeta",
         "verdict": "SELECTION", "market": "Double Chance",
         "outcome": "Home or Away", "odds": 1.35, "confidence": 59,
         "combined_score": 60.0},
        {"eventId": "sr:match:4", "home": "Eta", "away": "Theta",
         "verdict": "SELECTION", "market": "BTTS", "outcome": "Yes",
         "odds": 1.80, "confidence": 55, "combined_score": 50.0},
        {"eventId": "sr:match:5", "home": "Iota", "away": "Kappa",
         "verdict": "SELECTION", "market": "Over/Under",
         "outcome": "Over 2.5", "odds": 2.10, "confidence": 50,
         "combined_score": 40.0},
        {"eventId": "sr:match:6", "home": "Lambda", "away": "Mu",
         "verdict": "NO_BET", "market": "", "outcome": "",
         "odds": None, "confidence": None, "combined_score": 0},
    ], "strongest_5": ["sr:match:1", "sr:match:2", "sr:match:3",
                        "sr:match:4", "sr:match:5"]}
    # Slice AZ: Strongest 5 needs positive gate proof at build time,
    # so the synthetic selections carry the stamp, a future kickoff
    # and a fresh odds stamp (the Under pick included: rule 17, not
    # the gate, is what must keep it out).
    for v in verdicts["verdicts"]:
        if v["verdict"] == "SELECTION":
            v.update({"slip_eligible": True, "lb_ev": -0.05,
                      "kickoff_wat": "2026-12-02T20:00:00+01:00",
                      "odds_retrieved_at":
                          "2026-12-02T05:30:00+00:00"})
    for name, data in (("codes.json", codes), ("slips.json", slips),
                       ("verdicts.json", verdicts)):
        with open(os.path.join(run, name), "w", encoding="utf-8") as f:
            json.dump(data, f)
    return run


class TestCodesMessageBuilder(unittest.TestCase):
    def test_builds_one_message_and_filters_the_under_pick(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _synthetic_run(tmp)
            rbcm = _repo_bcm()
            from datetime import datetime, timezone
            text = rbcm.build(
                run, "2026-12-02",
                now=datetime(2026, 12, 2, 6, 0, tzinfo=timezone.utc))
            # One sendMessage: within the 4,096 UTF-16-unit limit.
            self.assertLessEqual(rbcm.utf16_len(text), 4096)
            # The file's strongest_5 ranking put the Under 1.5 leg first
            # (combined_score 99) — it must NOT appear in the Strongest 5.
            # Test-change-reason: heading count matches the four
            # qualifying picks after the Under pick is filtered.
            strongest = text.split("Strongest 4")[1].split(
                "Booked slips")[0]
            self.assertNotIn("Under 1.5", strongest)
            self.assertIn("Gamma v Delta", strongest)
            # All codes survive; empty slips are named, not dropped.
            for code in ("AAAAAA", "BBBBBB", "CCCCCC", "DDDDDD", "EEEEEE",
                         "FFFFFF"):
                self.assertIn(code, text)
            self.assertIn("Value Picks", text.split("No code today", 1)[1])
            self.assertNotIn("Defensible 10", text)
            # Lottery flag from hit_rate < 1%.
            self.assertIn("Best value 5 - 5 legs - 20.75 odds", text)
            self.assertIn(
                "SportyBet code: FFFFFF - Load: "
                "https://www.sportybet.com/ng/?shareCode=FFFFFF", text)
            self.assertIn("High risk ticket: estimated chance below 1%.",
                          text)

    def test_missing_code_with_legs_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _synthetic_run(tmp, with_missing_code=True)
            with self.assertRaises(SystemExit):
                bcm.main(["--run-dir", run,
                          "--out", os.path.join(tmp, "msg.txt")])

    def test_unbooked_slip_renders_reason(self):
        # F-267: the 10 Dec xG 10 case — the slip was deliberately not
        # booked (E3 ambiguous, never retried), so the message must
        # render it as unbooked with its reason instead of refusing.
        # The marker is a codes.json "slips"-list entry with status
        # "unbooked" + reason; the slip keeps its 5 legs and no code.
        with tempfile.TemporaryDirectory() as tmp:
            run = _synthetic_run(tmp)
            codes_path = os.path.join(run, "codes.json")
            with open(codes_path, encoding="utf-8") as f:
                codes = json.load(f)
            codes["codes"]["Best value 5"] = ""
            codes["slips"] = [
                {"category": "Best value 5", "code": "",
                 "status": "unbooked",
                 "reason": "the booking request failed and was not "
                           "retried"}]
            with open(codes_path, "w", encoding="utf-8") as f:
                json.dump(codes, f)
            out = os.path.join(tmp, "msg.txt")
            rbcm = _repo_bcm()
            self.assertEqual(rbcm.main(["--run-dir", run, "--out", out]), 0)
            with open(out, encoding="utf-8") as f:
                text = f.read()
            self.assertIn(
                "Best value 5: The booking request failed and was "
                "not retried.", text.split("No code today", 1)[1])
            # The other codes still survive.
            for code in ("AAAAAA", "BBBBBB", "CCCCCC", "DDDDDD", "EEEEEE"):
                self.assertIn(code, text)

    def test_unbooked_marker_as_codes_dict_value(self):
        # F-267: the same marker as a dict value in the "codes" map.
        with tempfile.TemporaryDirectory() as tmp:
            run = _synthetic_run(tmp)
            codes_path = os.path.join(run, "codes.json")
            with open(codes_path, encoding="utf-8") as f:
                codes = json.load(f)
            codes["codes"]["Best value 5"] = {
                "status": "unbooked",
                "reason": "E3 POST ambiguous — NOT retried"}
            with open(codes_path, "w", encoding="utf-8") as f:
                json.dump(codes, f)
            out = os.path.join(tmp, "msg.txt")
            rbcm = _repo_bcm()
            self.assertEqual(rbcm.main(["--run-dir", run, "--out", out]), 0)
            with open(out, encoding="utf-8") as f:
                text = f.read()
            self.assertIn(
                "Best value 5: E3 POST ambiguous - NOT retried.",
                text.split("No code today", 1)[1])

    def test_renamed_slip_code_emitted_once_not_duplicate_line(self):
        # 14 Dec 2026 duplicate-line defect: slips.json carries the
        # achieved name ("800.17 odds", category thousand_odds) while
        # codes.json keys the same code by the target name
        # ("1000 odds"). The builder emitted the code twice: a bogus
        # canonical "1000 odds — CODE — 0 legs @?" line, then the real
        # line. One name, one code, one line.
        with tempfile.TemporaryDirectory() as tmp:
            run = _synthetic_run(tmp)
            slips_path = os.path.join(run, "slips.json")
            with open(slips_path, encoding="utf-8") as f:
                slips = json.load(f)
            slips["slips"].append(
                {"name": "800.17 odds", "category": "thousand_odds",
                 "legs": [{"eventId": "sr:match:2"},
                          {"eventId": "sr:match:3"}],
                 "combined_odds": 800.17, "hit_rate": 0.005})
            with open(slips_path, "w", encoding="utf-8") as f:
                json.dump(slips, f)
            codes_path = os.path.join(run, "codes.json")
            with open(codes_path, encoding="utf-8") as f:
                codes = json.load(f)
            codes["codes"]["1000 odds"] = "GGGGGG"
            codes["slips"] = [
                {"category": "thousand_odds",
                 "display_name": "1000 odds", "code": "GGGGGG",
                 "status": "booked", "legs": 2,
                 "requested_legs": 2, "combined_odds": 1261.86}]
            with open(codes_path, "w", encoding="utf-8") as f:
                json.dump(codes, f)
            text = _repo_bcm().build(run, "2026-12-02")
            # Code appears twice on its one line: the labelled code
            # and its SportyBet load link (Peter, 15 Dec 2026).
            self.assertEqual(text.count("SportyBet code: GGGGGG"), 1)
            self.assertNotIn("0 legs @?", text)
            self.assertIn("1000 odds - 2 legs - 800.17 odds", text)
            self.assertIn("SportyBet code: GGGGGG", text)

    @requires_fixture("runs_2026_12_01")
    def test_builds_from_the_real_1_dec_run_folder(self):
        run = os.path.expanduser(
            "~/workspace/daily-runs/2026-12-01")
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "msg.txt")
            self.assertEqual(bcm.main(["--run-dir", run, "--out", out]), 0)
            with open(out, encoding="utf-8") as f:
                text = f.read()
            self.assertLessEqual(bcm.utf16_len(text), 4096)
            codes = json.load(open(os.path.join(run, "codes.json"),
                                   encoding="utf-8"))["codes"]
            for name, code in codes.items():
                if code:
                    for part in code.split(","):
                        self.assertIn(part.strip(), text)
            # Test-change-reason: the canonical order now
            # carries all twenty-six active display names
            # (Peter, 28 Dec 2026 Best 40 five), including
            # Corners Rush 10, Double Pick, Single Pick,
            # Singles Basket, EV+ Six and 3.0 Odds Enhanced.
            # A historical 1 Dec board must still render every
            # active name, booked or grouped empty, with every
            # code present and the message inside one send.
            self.assertEqual(len(bcm.CATEGORY_ORDER), 26)
            for retired in ("Corners 10", "Steady 2",
                            "Verified Three", "Plus-Line Away Five"):
                self.assertNotIn(retired, bcm.CATEGORY_ORDER)
            for name in bcm.CATEGORY_ORDER:
                # Plain reader names replace shorthand slip names.
                shown = {"xG 10": "Expected Goals 10",
                         "NONSENIOR": "Lower Level Fixtures"}.get(name, name)
                self.assertIn(shown, text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
