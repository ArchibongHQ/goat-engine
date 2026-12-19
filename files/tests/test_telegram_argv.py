#!/usr/bin/env python3
"""Scratch proof for the Telegram sender argv fix. FAKE token only.

Run: python3 test_telegram_argv.py   (from this directory)
No network beyond 127.0.0.1, no real credential read.
"""
import importlib.util
import io
import json
import os
import stat
import sys
import tempfile
import threading
import time
import types
import unittest
from contextlib import redirect_stderr
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FAKE = "000000000:FAKE-TOKEN-FOR-ARGV-TEST-ONLY"
SECRET_TEXT = "payload-text-must-not-be-in-argv"

sys.path.insert(0, os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..")))

spec = importlib.util.spec_from_file_location(
    "send_telegram_patched",
    os.path.normpath(os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..",
        "send_telegram.py")))
st = importlib.util.module_from_spec(spec)
spec.loader.exec_module(st)


class FakeRun:
    """Stand-in for subprocess.run capturing argv + stdin config."""

    def __init__(self, responses):
        self.responses = list(responses)  # list of (http_code, dict)
        self.calls = []

    def __call__(self, argv, input=None, capture_output=None, timeout=None):
        call = {"argv": list(argv), "input": input or b""}
        if "-d" in argv:
            path = argv[argv.index("-d") + 1]
            assert path.startswith("@"), path
            call["payload_path"] = path[1:]
            call["payload_mode"] = stat.S_IMODE(os.stat(path[1:]).st_mode)
            with open(path[1:], "rb") as f:
                call["payload_body"] = f.read()
        self.calls.append(call)
        response = self.responses.pop(0)
        http_code, payload = response[:2]
        stdout = response[2] if len(response) > 2 else str(http_code)
        out_path = argv[argv.index("-o") + 1]
        with open(out_path, "wb") as f:
            f.write(json.dumps(payload).encode())
        return types.SimpleNamespace(returncode=0,
                                     stdout=stdout.encode())


class ArgvHygiene(unittest.TestCase):
    def setUp(self):
        self.real_run = st.subprocess.run
        if hasattr(st, "_LAST_SETUP_SECONDS"):
            st._LAST_SETUP_SECONDS = None

    def tearDown(self):
        st.subprocess.run = self.real_run
        if hasattr(st, "_LAST_SETUP_SECONDS"):
            st._LAST_SETUP_SECONDS = None

    def assert_clean_argv(self, argv, *extra_secrets):
        joined = "\x00".join(argv)
        self.assertNotIn(FAKE, joined)
        self.assertNotIn("api.telegram.org", joined)
        for secret in extra_secrets:
            self.assertNotIn(secret, joined)
        self.assertIn("-K", argv)
        self.assertEqual(argv[argv.index("-K") + 1], "-")

    def test_api_get_url_only_in_stdin_config(self):
        fake = FakeRun([(200, {"ok": True, "result": {"id": 1}})])
        st.subprocess.run = fake
        self.assertEqual(st.api_get("getMe", token_override=FAKE), {"id": 1})
        (call,) = fake.calls
        self.assert_clean_argv(call["argv"])
        # 18 Dec 2026: proxy CONNECT plus TLS setup exceeded the
        # 15 s and then 30 s connect caps. The starting cap must
        # stay at 45 s or more, then adapt from measured setup.
        argv = call["argv"]
        self.assertGreaterEqual(
            int(argv[argv.index("--connect-timeout") + 1]), 45)
        # build_url percent-quotes the token (colon -> %3A); that exact
        # URL must be in the stdin config and nowhere in argv.
        import urllib.parse
        self.assertIn(("url = \"https://api.telegram.org/bot%s/getMe\""
                       % urllib.parse.quote(FAKE, safe="")).encode(),
                      call["input"])

    def test_measured_setup_raises_next_connect_cap(self):
        fake = FakeRun([
            (200, {"ok": True, "result": {"id": 1}},
             "200 40.000 42.000 43.000"),
            (200, {"ok": True, "result": {"id": 2}},
             "200 1.000 2.000 3.000")])
        st.subprocess.run = fake
        st.api_get("getMe", token_override=FAKE, timeout=120)
        self.assertAlmostEqual(st.last_setup_seconds(), 42.0)
        st.api_get("getMe", token_override=FAKE, timeout=120)
        argv = fake.calls[1]["argv"]
        self.assertGreaterEqual(
            int(argv[argv.index("--connect-timeout") + 1]), 75)
        self.assert_clean_argv(argv)

    def test_api_post_json_payload_0600_temp_not_argv(self):
        fake = FakeRun([(200, {"ok": True, "result": {"message_id": 7}})])
        st.subprocess.run = fake
        payload = {"chat_id": 424242, "text": SECRET_TEXT}
        st.api_post_json("sendMessage", payload, token_override=FAKE)
        (call,) = fake.calls
        self.assert_clean_argv(call["argv"], SECRET_TEXT, "424242")
        self.assertEqual(call["payload_mode"], 0o600)
        self.assertEqual(json.loads(call["payload_body"]), payload)
        self.assertFalse(os.path.exists(call["payload_path"]),
                         "payload temp file must be deleted after the call")

    def test_payload_temp_survives_429_retry_then_deleted(self):
        fake = FakeRun([
            (429, {"ok": False, "error_code": 429,
                   "parameters": {"retry_after": 0}}),
            (200, {"ok": True, "result": {"message_id": 8}})])
        st.subprocess.run = fake
        st.api_post_json("sendMessage", {"chat_id": 1, "text": "x"},
                         token_override=FAKE)
        self.assertEqual(len(fake.calls), 2)
        for call in fake.calls:  # readable on both attempts
            self.assertEqual(json.loads(call["payload_body"])["text"], "x")
            self.assert_clean_argv(call["argv"])
        self.assertFalse(os.path.exists(fake.calls[0]["payload_path"]))

    def test_transient_404_retries_once_inside_budget(self):
        fake = FakeRun([
            (404, {"ok": False, "error_code": 404,
                   "description": "Not Found " + FAKE}),
            (200, {"ok": True, "result": {"id": 3}})])
        st.subprocess.run = fake
        self.assertEqual(
            st.api_get("getMe", token_override=FAKE, timeout=30),
            {"id": 3})
        self.assertEqual(len(fake.calls), 2)
        caps = [float(c["argv"][c["argv"].index("-m") + 1])
                for c in fake.calls]
        self.assertLessEqual(caps[0], 30)
        self.assertLessEqual(caps[1], caps[0])
        for call in fake.calls:
            self.assert_clean_argv(call["argv"])

    def test_persistent_404_terminal_vault_guidance_no_token(self):
        fake = FakeRun([
            (404, {"ok": False, "error_code": 404,
                   "description": "Not Found " + FAKE}),
            (404, {"ok": False, "error_code": 404,
                   "description": "Not Found " + FAKE})])
        st.subprocess.run = fake
        with self.assertRaises(st.TelegramError) as ctx:
            st.api_get("getMe", token_override=FAKE, timeout=30)
        self.assertEqual(len(fake.calls), 2)
        self.assertEqual(ctx.exception.kind, "terminal")
        self.assertEqual(ctx.exception.error_code, 404)
        message = str(ctx.exception)
        self.assertIn("Secure Vault", message)
        self.assertIn("never paste", message)
        self.assertNotIn(".env", message)
        self.assertNotIn(FAKE, message)
        for call in fake.calls:
            self.assert_clean_argv(call["argv"])

    def test_multipart_fields_only_in_stdin_config(self):
        fake = FakeRun([(200, {"ok": True, "result": {"message_id": 9}})])
        st.subprocess.run = fake
        fields = ["--form-string", "chat_id=424242",
                  "-F", "document=@/tmp/report-secret-name.html",
                  "--form-string", "caption=" + SECRET_TEXT]
        st.api_post_multipart("sendDocument", fields, token_override=FAKE)
        (call,) = fake.calls
        self.assert_clean_argv(call["argv"], SECRET_TEXT, "424242",
                               "report-secret-name")
        for line in (b'form-string = "chat_id=424242"',
                     b'form = "document=@/tmp/report-secret-name.html"',
                     ('form-string = "caption=%s"' % SECRET_TEXT).encode()):
            self.assertIn(line, call["input"])

    def test_multipart_unknown_arg_fails_closed(self):
        with self.assertRaises(st.TelegramError):
            st.api_post_multipart("sendDocument",
                                  ["--data", "x"], token_override=FAKE)

    def test_argv_guard_refuses_bot_url_without_echoing_it(self):
        with self.assertRaises(st.TelegramError) as ctx:
            st.curl_call(["https://api.telegram.org/bot%s/getMe" % FAKE], 5)
        self.assertNotIn(FAKE, str(ctx.exception))

    def test_config_line_escaping_blocks_injection(self):
        self.assertEqual(st._curl_config_line("url", 'a"b\\c'),
                         'url = "a\\"b\\\\c"')
        # A newline in a value is escaped, never a raw config line break,
        # so it cannot inject a second option.
        line = st._curl_config_line("form-string", "x\noutput = \"/tmp/pwn\"")
        self.assertNotIn("\n", line)
        self.assertEqual(line, 'form-string = "x\\noutput = \\"/tmp/pwn\\""')

    def test_token_flag_is_gone(self):
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                st.main(["--token", FAKE, "verify"])
        self.assertEqual(ctx.exception.code, 2)  # argparse: unrecognized


class PsWatchIntegration(unittest.TestCase):
    """Real curl against a slow 127.0.0.1 server while a watcher scans
    /proc/*/cmdline (the ps view) for the fake token. Proves both that
    the URL still reaches the server (via stdin config) and that it is
    never visible in any process's argv. Counts only; matches are never
    printed."""

    def test_ps_watch_never_sees_fake_token(self):
        received = {}

        class Handler(BaseHTTPRequestHandler):
            def _handle(self):
                length = int(self.headers.get("Content-Length") or 0)
                received["path"] = self.path
                received["body"] = self.rfile.read(length) if length else b""
                received["ctype"] = self.headers.get("Content-Type", "")
                time.sleep(1.2)  # keep curl alive for the watcher
                body = json.dumps(
                    {"ok": True, "result": {"message_id": 11}}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_GET = _handle
            do_POST = _handle

            def log_message(self, *a):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()

        hits = {"token": 0, "host": 0, "curl_seen": 0, "scans": 0}
        stop = threading.Event()

        def watch():
            while not stop.is_set():
                hits["scans"] += 1
                for pid in os.listdir("/proc"):
                    if not pid.isdigit():
                        continue
                    try:
                        with open("/proc/%s/cmdline" % pid, "rb") as f:
                            cmd = f.read()
                    except OSError:
                        continue
                    if cmd.startswith(b"curl\x00"):
                        hits["curl_seen"] += 1
                    if FAKE.encode() in cmd:
                        hits["token"] += 1
                    if b"api.telegram.org" in cmd:
                        hits["host"] += 1
                time.sleep(0.02)

        watcher = threading.Thread(target=watch, daemon=True)
        real_build_url = st.build_url
        st.build_url = lambda method, token_override=None: (
            "http://127.0.0.1:%d/bot%s/%s" % (port, FAKE, method))
        try:
            watcher.start()
            # JSON POST: URL via stdin config, payload via 0600 temp.
            result = st.api_post_json(
                "sendMessage", {"chat_id": 424242, "text": SECRET_TEXT},
                token_override=FAKE, timeout=10)
            self.assertEqual(result, {"message_id": 11})
            self.assertEqual(received["path"],
                             "/bot%s/sendMessage" % FAKE)
            self.assertEqual(json.loads(received["body"])["text"],
                             SECRET_TEXT)
            # Multipart: form/form-string config lines must really work.
            # Suite TMPDIR is workspace scratch; /tmp is a small
            # tmpfs that other work can fill (19 Dec 2026 ENOSPC).
            fd, doc = tempfile.mkstemp(prefix="argv-test-doc-",
                                       suffix=".txt")
            with os.fdopen(fd, "w") as f:
                f.write("document-bytes")
            try:
                st.api_post_multipart(
                    "sendDocument",
                    ["--form-string", "chat_id=424242",
                     "-F", "document=@" + doc,
                     "--form-string",
                     "caption=" + SECRET_TEXT + '\nsecond "line" \\ end'],
                    token_override=FAKE, timeout=10)
            finally:
                os.remove(doc)
            self.assertIn(b"document-bytes", received["body"])
            self.assertIn(SECRET_TEXT.encode(), received["body"])
            self.assertIn(b'second "line" \\ end', received["body"])
            self.assertIn(b"424242", received["body"])
        finally:
            stop.set()
            watcher.join(timeout=5)
            st.build_url = real_build_url
            server.shutdown()
            server.server_close()

        print("ps-watch: scans=%d curl_sightings=%d token_hits=%d "
              "host_hits=%d" % (hits["scans"], hits["curl_seen"],
                                hits["token"], hits["host"]))
        self.assertGreater(hits["curl_seen"], 0,
                           "watcher never saw curl: proof would be vacuous")
        self.assertEqual(hits["token"], 0)
        # host_hits is informational only: other (unpatched, live)
        # processes on this VM may legitimately be counted here. The
        # fake token is unique to this test, so token_hits==0 is the
        # sound assertion for the patched code.


if __name__ == "__main__":
    unittest.main(verbosity=2)
