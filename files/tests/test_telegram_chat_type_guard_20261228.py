"""Chat type guard tests, lane 4540, 28 December 2026.

Board codes must only ever go to a private chat. Telegram private
chat ids are positive, group ids are negative, supergroup and
channel ids carry the -100 prefix, and zero is not a chat. Every
sender resolves the chat through load_chat_id, so the guard lives
there and covers the flag, the saved file and the env alike.
"""
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

# Stub sibling modules so the sender imports alone in staging.
for _name in ("goat_env", "delivery_ledger", "reader_wording"):
    if _name not in sys.modules:
        sys.modules[_name] = types.ModuleType(_name)
sys.modules["goat_env"].get = lambda key, default=None: os.environ.get(key, default)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import send_telegram as st  # noqa: E402


class ChatTypeGuardTest(unittest.TestCase):
    def assert_refused(self, fn):
        with self.assertRaises(st.TelegramError) as ctx:
            fn()
        self.assertIn("telegram_chat_not_private", str(ctx.exception))

    def test_private_flag_passes(self):
        self.assertEqual(st.load_chat_id("123456789"), 123456789)

    def test_group_flag_refused(self):
        self.assert_refused(lambda: st.load_chat_id("-481516234"))

    def test_supergroup_flag_refused(self):
        self.assert_refused(lambda: st.load_chat_id("-1001234567890"))

    def test_zero_flag_refused(self):
        self.assert_refused(lambda: st.load_chat_id("0"))

    def test_saved_group_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "chat.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"chat_id": -1001234567890}, f)
            with mock.patch.object(st, "CHAT_FILE", path):
                self.assert_refused(lambda: st.load_chat_id(None))

    def test_saved_boolean_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "chat.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"chat_id": True}, f)
            with mock.patch.object(st, "CHAT_FILE", path), \
                    mock.patch.dict(os.environ, {}, clear=True):
                with self.assertRaises(st.TelegramError):
                    st.load_chat_id(None)

    def test_saved_private_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "chat.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"chat_id": 987654321}, f)
            with mock.patch.object(st, "CHAT_FILE", path):
                self.assertEqual(st.load_chat_id(None), 987654321)

    def test_env_group_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = os.path.join(tmp, "absent.json")
            with mock.patch.object(st, "CHAT_FILE", missing), \
                    mock.patch.dict(os.environ,
                                    {"TELEGRAM_CHAT_ID": "-481516234"}):
                self.assert_refused(lambda: st.load_chat_id(None))

    def test_env_private_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = os.path.join(tmp, "absent.json")
            with mock.patch.object(st, "CHAT_FILE", missing), \
                    mock.patch.dict(os.environ,
                                    {"TELEGRAM_CHAT_ID": "123456789"}):
                self.assertEqual(st.load_chat_id(None), 123456789)


if __name__ == "__main__":
    unittest.main()
