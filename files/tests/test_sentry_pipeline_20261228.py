"""Tests for sentry_pipeline, lane 4535.

Every test injects a fake transport. No test touches the network,
reads a real DSN, or sends a live event. The DSN below is synthetic.
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sentry_pipeline import PipelineErrorCapture, redact_message

DSN = "https://abc123@o123456.ingest.de.sentry.io/7654321"


class FakeTransport:
    """Records calls and returns a canned Sentry reply."""

    def __init__(self, status=200, body='{"id":"event-1"}', raises=None):
        self.status = status
        self.body = body
        self.raises = raises
        self.calls = []

    def __call__(self, url, body, headers, timeout):
        self.calls.append({"url": url, "body": body, "headers": headers,
                           "timeout": timeout})
        if self.raises:
            raise self.raises
        return self.status, self.body


def make_capture(transport, **kwargs):
    kwargs.setdefault("dsn", DSN)
    kwargs.setdefault("environment", "production")
    return PipelineErrorCapture(transport=transport, **kwargs)


class SentryPipelineTests(unittest.TestCase):
    def test_unconfigured_refuses_with_zero_network(self):
        transport = FakeTransport()
        capture = PipelineErrorCapture(dsn="", transport=transport)
        result = capture.capture(ValueError("boom"))
        self.assertFalse(result["captured"])
        self.assertEqual(result["reason"], "vendor_not_configured")
        self.assertEqual(transport.calls, [])

    def test_wrong_host_refuses_with_zero_network(self):
        transport = FakeTransport()
        capture = make_capture(
            transport, dsn="https://abc123@o123456.ingest.evil.example/1")
        result = capture.capture(ValueError("boom"))
        self.assertFalse(result["captured"])
        self.assertEqual(result["reason"], "dsn_malformed")
        self.assertEqual(transport.calls, [])
        self.assertNotIn("abc123", json.dumps(result))

    def test_event_shape_and_returned_id(self):
        transport = FakeTransport()
        capture = make_capture(transport)
        try:
            raise RuntimeError("sweep failed for user@example.com")
        except RuntimeError as err:
            result = capture.capture(err, context={"route": "sweep"})
        self.assertTrue(result["captured"])
        self.assertEqual(result["event_id"], "event-1")
        self.assertEqual(len(transport.calls), 1)
        call = transport.calls[0]
        self.assertTrue(call["url"].endswith("/api/7654321/envelope/"))
        lines = call["body"].decode("utf-8").strip().split("\n")
        header = json.loads(lines[0])
        item_header = json.loads(lines[1])
        event = json.loads(lines[2])
        self.assertEqual(header["event_id"], event["event_id"])
        self.assertEqual(item_header["type"], "event")
        self.assertEqual(event["level"], "error")
        self.assertEqual(event["environment"], "production")
        self.assertEqual(event["release"], "release_absent")
        self.assertEqual(event["exception"]["values"][0]["type"],
                         "RuntimeError")
        self.assertNotIn("user@example.com", call["body"].decode("utf-8"))
        frames = event["exception"]["values"][0]["stacktrace"]["frames"]
        self.assertTrue(frames)
        for frame in frames:
            self.assertNotIn("/", frame["filename"])
            self.assertIn("lineno", frame)
            self.assertNotIn("vars", frame)

    def test_redaction_strips_secrets_urls_and_home_paths(self):
        text = redact_message(
            "GET https://api.example.com/x?token=sekrit123 failed "
            "Bearer abc.def.ghi at /home/hatch/workspace/run.log "
            "key=AIzaSyD1234567890abcdefghij")
        self.assertNotIn("sekrit123", text)
        self.assertNotIn("abc.def.ghi", text)
        self.assertNotIn("/home/hatch", text)
        self.assertNotIn("AIzaSyD", text)

    def test_message_cap_has_named_marker(self):
        text = redact_message("x" * 2000)
        self.assertLessEqual(len(text), 1015)
        self.assertIn("[truncated]", text)

    def test_network_failure_is_named_and_never_raises(self):
        transport = FakeTransport(raises=OSError("down"))
        capture = make_capture(transport)
        result = capture.capture(ValueError("boom"))
        self.assertFalse(result["captured"])
        self.assertEqual(result["reason"], "vendor_unavailable")

    def test_non_200_is_named_failure(self):
        transport = FakeTransport(status=429, body="{}")
        capture = make_capture(transport)
        result = capture.capture(ValueError("boom"))
        self.assertFalse(result["captured"])
        self.assertEqual(result["reason"], "vendor_http_429")

    def test_storm_cap_refuses_beyond_limit(self):
        transport = FakeTransport()
        capture = make_capture(transport, max_events=2)
        self.assertTrue(capture.capture(ValueError("a"))["captured"])
        self.assertTrue(capture.capture(ValueError("b"))["captured"])
        result = capture.capture(ValueError("c"))
        self.assertFalse(result["captured"])
        self.assertEqual(result["reason"], "rate_limited")
        self.assertEqual(len(transport.calls), 2)


if __name__ == "__main__":
    unittest.main()
