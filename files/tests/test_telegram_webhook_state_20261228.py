"""Webhook state guard: polling refuses by name while a webhook is set."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import telegram_agent as ta


class FakeTransport:
    def __init__(self, info):
        self.info = info
        self.calls = []

    def get_webhook_info(self):
        self.calls.append("webhook")
        return self.info

    def get_updates(self, **kwargs):
        self.calls.append("updates")
        return []


class Ctx:
    state_path = "/tmp/lane4549-state.json"
    log_path = "/tmp/lane4549-log.jsonl"


class WebhookStateTests(unittest.TestCase):
    def test_empty_url_allows_polling(self):
        self.assertEqual(ta.check_webhook_state({"url": "", "pending_update_count": 0}), {"webhook_set": False, "pending_update_count": 0})

    def test_set_webhook_refuses_without_printing_url(self):
        with self.assertRaises(RuntimeError) as caught:
            ta.check_webhook_state({"url": "https://example.invalid/secret-path", "pending_update_count": 3})
        self.assertIn("webhook_set_polling_refused", str(caught.exception))
        self.assertNotIn("secret-path", str(caught.exception))
        self.assertIn("pending_update_count=3", str(caught.exception))

    def test_malformed_info_refuses(self):
        for info in (None, [], {}, {"url": None}, {"url": 7}):
            with self.assertRaises(RuntimeError) as caught:
                ta.check_webhook_state(info)
            self.assertIn("webhook_state_unreadable", str(caught.exception))

    def test_poll_window_checks_before_updates(self):
        transport = FakeTransport({"url": "https://example.invalid/hook"})
        with self.assertRaises(RuntimeError):
            ta.poll_window(transport, Ctx(), window_seconds=1)
        self.assertEqual(transport.calls, ["webhook"])

    def test_poll_window_empty_webhook_polls(self):
        transport = FakeTransport({"url": ""})
        total = ta.poll_window(transport, Ctx(), window_seconds=0)
        self.assertEqual(total["updates"], 0)
        self.assertEqual(transport.calls, ["webhook", "updates"])


if __name__ == "__main__":
    unittest.main()
