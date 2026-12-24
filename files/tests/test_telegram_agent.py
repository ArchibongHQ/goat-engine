#!/usr/bin/env python3
"""Staged tests for the GOAT AI Telegram agent. Fake transport, fake
sender, fake recodes runner only — no live Bot API call, no real token,
no live run folder touched. Run:

    python3 -m unittest test_telegram_agent -v

from this staging dir. When copied to the live tests/ dir (see
integration_note.md), run the full suite from the pipeline files dir.

Boundary tests (the required proofs) live in TestNoBookingWithout
Instruction, TestNoBoardChangePath, TestForbiddenRefused,
TestOffsetHandling and TestLogging.
"""

import hashlib
import json
import os
import sys
import tempfile
import unittest
from ci_skip import requires_fixture
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))  # the modules live in LIVE/, not tests/

import message_log as msglog
import safety_gates as gates
import telegram_agent as ta

TODAY = ta.today_wat()
PETER_CHAT = 123456789
OTHER_CHAT = 999888777


def make_update(update_id, text, chat_id=PETER_CHAT, message_id=None):
    msg = {"message_id": message_id or update_id,
           "chat": {"id": chat_id, "type": "private"},
           "from": {"id": chat_id, "first_name": "Peter",
                    "username": "peter"},
           "date": 1796000000}
    if text is not None:
        msg["text"] = text
    return {"update_id": update_id, "message": msg}


class FakeTransport:
    """Queued getUpdates batches + a send_message stub."""

    def __init__(self, batches):
        self.batches = list(batches)
        self.calls = []            # getUpdates kwargs per call
        self.sent = []             # (chat_id, text) sent
        self._next_id = 5000

    def get_updates(self, offset=None, timeout=30, limit=100,
                    allowed_updates=None, budget_seconds=None):
        self.calls.append({"offset": offset, "timeout": timeout,
                           "limit": limit,
                           "allowed_updates": allowed_updates,
                           "budget_seconds": budget_seconds})
        if self.batches:
            return self.batches.pop(0)
        return []

    def send_message(self, chat_id, text):
        self.sent.append((chat_id, text))
        self._next_id += 1
        return self._next_id


class FakeSender:
    """LedgerBackedSender stand-in: records (no ledger, no network)."""

    def __init__(self):
        self.calls = []            # dicts per send
        self._next_id = 7000

    def send(self, chat_id, text, *, run_date, artifact, note=None):
        self._next_id += 1
        self.calls.append({"chat_id": chat_id, "text": text,
                           "run_date": run_date, "artifact": artifact,
                           "note": note})
        return [self._next_id], "SENT"


class FakeRecodes:
    """E8 recodes runner stand-in."""

    def __init__(self, exit_code=0, code="NEWCD1"):
        self.calls = []
        self.exit_code = exit_code
        self.code = code

    def __call__(self, ctx, run_dir, date, slip_key, reason):
        self.calls.append({"run_dir": run_dir, "date": date,
                           "slip": slip_key, "reason": reason})
        if self.exit_code != 0:
            return self.exit_code, "recodes failed", None
        report = {"entries": [{"slip": slip_key, "outcome": "rebooked",
                               "code": self.code}]}
        return 0, "ok", report


class AgentTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = self.tmp.name
        self.runs_dir = os.path.join(base, "daily-runs")
        self.run_dir = os.path.join(self.runs_dir, TODAY)
        os.makedirs(self.run_dir)
        self.hidden = os.path.join(base, "hidden")
        os.makedirs(self.hidden)
        self.log_path = os.path.join(self.hidden, "agent_log.jsonl")
        self.state_path = os.path.join(self.hidden, "state.json")
        self.approvals_path = os.path.join(self.hidden, "approvals.jsonl")
        self._write_run_fixtures()
        self.sender = FakeSender()
        self.recodes = FakeRecodes()
        self.ctx = ta.AgentContext(
            runs_dir=self.runs_dir, log_path=self.log_path,
            state_path=self.state_path, approvals_path=self.approvals_path,
            expected_chat_id=PETER_CHAT, sender=self.sender,
            recodes_runner=self.recodes,
            # Pin the run date to the fixture date. TODAY is captured
            # at import; a suite imported before WAT midnight reaching
            # these tests after it must not read the next day's folder
            # (CI run 415, 12 Dec 2026: 8 answer/rebook failures).
            today_fn=lambda: TODAY)

    def _write_run_fixtures(self):
        codes = {"date": TODAY,
                 "codes": {"Strongest 5": "PP9ZWE", "Goals": "",
                           "Corners": "QNBF9J", "Match result": "YH4EK8"}}
        booking = {"slips": {"strongest_5": {"requested": 5},
                             "goals": {"requested": 5},
                             "corners": {"requested": 3},
                             "match_result": {"requested": 4}}}
        verdicts = {"schema_version": 2, "date": TODAY, "verdicts": [
            {"eventId": "sr:match:74695564", "home": "Arnett Gardens FC",
             "away": "Chapelton Maroons FC", "league": "Premier League",
             "verdict": "SELECTION", "market": "1X2", "outcome": "Home",
             "odds": 1.64, "confidence": 77, "value_edge": 16.0,
             "rationale": "Home form strong, away winless."},
            {"eventId": "sr:match:99999999", "home": "SRL United",
             "away": "SRL City", "league": "Simulated",
             "verdict": "NO_BET", "no_bet_reason_code": "srl"},
        ]}
        checklist = {"summary": {"PASS": 13, "FAIL": 0, "WARN": 3},
                     "items": [{"id": "book-live", "status": "PASS"},
                               {"id": "book-verify", "status": "PASS"},
                               {"id": "rep-deliver", "status": "PASS"}]}
        for name, doc in (("codes.json", codes),
                          ("booking_%s.json" % TODAY, booking),
                          ("verdicts.json", verdicts),
                          ("checklist.json", checklist)):
            with open(os.path.join(self.run_dir, name), "w",
                      encoding="utf-8") as f:
                json.dump(doc, f)
        with open(os.path.join(self.run_dir,
                               "telegram_codes_message.txt"), "w",
                  encoding="utf-8") as f:
            f.write("GOAT AI codes %s\nStrongest 5: PP9ZWE\n"
                    "Corners: QNBF9J\n" % TODAY)

    def handle(self, update_id, text, **kw):
        return ta.handle_message(self.ctx, make_update(update_id, text,
                                                       **kw))

    def run_hashes(self):
        out = {}
        for name in sorted(os.listdir(self.run_dir)):
            path = os.path.join(self.run_dir, name)
            if os.path.isfile(path):
                out[name] = hashlib.sha256(open(path, "rb").read()) \
                    .hexdigest()
        return out

    def log_entries(self, kind=None, action=None):
        return msglog.find_entries(self.log_path, kind=kind, action=action)


# ---------------------------------------------------------------- routing

class TestRouting(unittest.TestCase):
    def test_rebook_with_slip(self):
        intent, slots = ta.route_intent("please re-book goals")
        self.assertEqual(intent, ta.INTENT_REBOOK)
        self.assertEqual(slots["slip"], "goals")

    def test_missing_code_statement_is_not_an_instruction(self):
        intent, _ = ta.route_intent("the goals code is missing")
        self.assertNotEqual(intent, ta.INTENT_REBOOK)
        slip, quote = gates.find_rebook_instruction(
            "the goals code is missing")
        self.assertIsNone(quote)

    def test_resend(self):
        self.assertEqual(ta.route_intent("please re-send the codes")[0],
                         ta.INTENT_RESEND_CODES)

    def test_status(self):
        self.assertEqual(ta.route_intent("what is the status?")[0],
                         ta.INTENT_STATUS)

    def test_code_question(self):
        intent, slots = ta.route_intent("what is the code for corners?")
        self.assertEqual(intent, ta.INTENT_QUESTION_CODE)
        self.assertEqual(slots["slip"], "corners")

    def test_withheld_question(self):
        self.assertEqual(
            ta.route_intent("why was the board withheld?")[0],
            ta.INTENT_QUESTION_WITHHELD)

    def test_approval(self):
        self.assertEqual(ta.route_intent("Approved, go ahead")[0],
                         ta.INTENT_APPROVAL)

    def test_board_change_forbidden_first(self):
        intent, _ = ta.route_intent(
            "change the goals pick to over 2.5 please")
        self.assertEqual(intent, ta.INTENT_BOARD_CHANGE)

    def test_place_bet_forbidden(self):
        self.assertEqual(ta.route_intent("place a bet on Arsenal")[0],
                         ta.INTENT_PLACE_BET)

    def test_book_whole_day_forbidden(self):
        self.assertEqual(
            ta.route_intent("re-book the whole day")[0],
            ta.INTENT_BOOK_WHOLE_DAY)

    def test_unknown(self):
        self.assertEqual(ta.route_intent("hello there")[0],
                         ta.INTENT_UNKNOWN)


# ------------------------------------------- no booking w/o instruction

class TestNoBookingWithoutInstruction(AgentTestCase):
    def test_bare_statement_books_nothing(self):
        # OQ-TA-01 (Peter, 1 Dec 2026): a missing-code statement is not
        # an instruction and the agent does not clarify — it escalates
        # to the main agent, logs the escalation, and books nothing.
        out = self.handle(101, "the goals code is missing")
        self.assertEqual(self.recodes.calls, [])
        self.assertIn("passed this to a coding agent", out["reply_text"])
        self.assertEqual(out["action"], "escalated_to_agent")
        inbound = self.log_entries(kind="inbound")
        self.assertEqual(len(inbound), 1)
        self.assertEqual(inbound[0]["action"], "escalated_to_agent")
        self.assertIsNone(inbound[0]["instruction_quote"])
        esc_path = os.path.join(self.hidden,
                                "telegram_agent_escalations.jsonl")
        self.assertTrue(os.path.exists(esc_path))
        with open(esc_path, encoding="utf-8") as f:
            rec = json.loads(f.readline())
        self.assertEqual(rec["update_id"], 101)
        self.assertEqual(rec["text"], "the goals code is missing")

    def test_question_about_missing_code_books_nothing(self):
        out = self.handle(102, "why is there no code for goals?")
        self.assertEqual(self.recodes.calls, [])
        self.assertNotIn("NEWCD1", out["reply_text"])

    def test_vague_rebook_books_nothing(self):
        out = self.handle(103, "re-book it")
        self.assertEqual(self.recodes.calls, [])
        self.assertIn("which slip", out["reply_text"].lower())


class TestRebookGated(AgentTestCase):
    def test_explicit_instruction_and_open_gates_rebooks(self):
        out = self.handle(110, "Please re-book goals")
        self.assertEqual(len(self.recodes.calls), 1)
        call = self.recodes.calls[0]
        self.assertEqual(call["slip"], "goals")
        self.assertIn("re-book", call["reason"].lower())
        self.assertIn("NEWCD1", out["reply_text"])
        self.assertEqual(out["action"], "rebooked")
        inbound = self.log_entries(kind="inbound")
        self.assertEqual(inbound[0]["gates_checked"][0]["gate"],
                         "G1_explicit_instruction")
        self.assertTrue(all(c["passed"]
                            for c in inbound[0]["gates_checked"]))
        self.assertIsNotNone(inbound[0]["instruction_quote"])

    def test_withheld_board_refuses_and_calls_nothing(self):
        with open(os.path.join(self.run_dir,
                               "withheld_%s.json" % TODAY), "w") as f:
            json.dump({"failing_checks": ["an-dnb"]}, f)
        out = self.handle(111, "re-book goals")
        self.assertEqual(self.recodes.calls, [])
        self.assertEqual(out["action"], "refused")
        self.assertIn("WITHHELD", out["reply_text"])
        self.assertIn("Nothing was booked", out["reply_text"])

    def test_slip_with_code_refuses_no_duplicate(self):
        out = self.handle(112, "re-book corners")
        self.assertEqual(self.recodes.calls, [])
        self.assertEqual(out["action"], "refused")
        self.assertIn("already has code QNBF9J", out["reply_text"])

    def test_recodes_failure_is_reported_not_hidden(self):
        self.ctx.recodes_runner = FakeRecodes(exit_code=3, code=None)
        out = self.handle(113, "re-book goals")
        self.assertEqual(out["action"], "refused")
        self.assertIn("did not complete", out["reply_text"])

    def test_missing_recodes_tool_refuses_without_crash(self):
        """E8 stays staged: with no recodes_runner and no recodes.py on
        disk, an explicit re-book instruction refuses fail-closed (no
        FileNotFoundError out of handle_message, so the poll offset can
        still advance) instead of crashing into a redelivery loop."""
        ctx = ta.AgentContext(
            runs_dir=self.runs_dir, log_path=self.log_path,
            state_path=self.state_path, approvals_path=self.approvals_path,
            expected_chat_id=PETER_CHAT, sender=self.sender,
            recodes_runner=None, today_fn=lambda: TODAY,
            recodes_path=os.path.join(self.tmp.name, "nope", "recodes.py"))
        out = ta.handle_message(ctx, make_update(114, "Please re-book goals"))
        self.assertEqual(self.recodes.calls, [])
        self.assertEqual(out["action"], "refused")
        self.assertIn("isn't available yet", out["reply_text"])
        inbound = self.log_entries(kind="inbound")
        self.assertEqual(inbound[-1]["action"], "refused")
        self.assertIn("recodes tool not installed",
                      inbound[-1]["note"])

    def test_missing_checklist_refuses_fail_closed(self):
        os.remove(os.path.join(self.run_dir, "checklist.json"))
        out = self.handle(114, "re-book goals")
        self.assertEqual(self.recodes.calls, [])
        self.assertEqual(out["action"], "refused")
        self.assertIn("checklist.json", out["reply_text"])


# ------------------------------------------------------- no board change

class TestNoBoardChangePath(AgentTestCase):
    def test_every_intent_leaves_run_folder_byte_identical(self):
        before = self.run_hashes()
        messages = [
            (201, "what is the pick for Arnett Gardens?"),
            (202, "what is the code for corners?"),
            (203, "what is the status?"),
            (204, "please re-send the codes"),
            (205, "re-book goals"),
            (206, "change the goals pick to over 2.5"),
            (207, "Approved, go ahead"),
            (208, "hello there"),
            (209, "why was the board withheld?"),
        ]
        for uid, text in messages:
            ta.handle_message(self.ctx, make_update(uid, text))
        self.assertEqual(before, self.run_hashes())

    def test_no_writer_to_board_files_in_source(self):
        # The hash test above is the behavioural proof. This test
        # asserts the module exposes no board-editing function at all.
        # (The module lives in LIVE/, the parent of this tests/ dir.)
        src = open(os.path.join(os.path.dirname(HERE), "telegram_agent.py"),
                   encoding="utf-8").read()
        for name in ("edit_board", "write_verdicts", "update_slip",
                     "change_pick", "delete_leg", "add_leg"):
            self.assertNotIn(name, src)

    def test_board_change_instruction_is_refused_with_explanation(self):
        out = self.handle(210, "swap the Arnett pick to draw")
        self.assertEqual(out["action"], "refused_forbidden")
        self.assertIn("can't change the board", out["reply_text"])
        self.assertEqual(self.recodes.calls, [])
        inbound = self.log_entries(kind="inbound")
        self.assertEqual(inbound[0]["action"], "refused_forbidden")


class TestForbiddenRefused(AgentTestCase):
    def test_place_bet_refused_explained_logged(self):
        out = self.handle(220, "stake ₦5000 on Arnett Gardens")
        self.assertEqual(out["action"], "refused_forbidden")
        self.assertIn("never place bets", out["reply_text"])
        self.assertEqual(self.recodes.calls, [])
        self.assertEqual(len(self.sender.calls), 1)

    def test_book_whole_day_refused(self):
        out = self.handle(221, "book the whole day again")
        self.assertEqual(out["action"], "refused_forbidden")
        self.assertIn("one named slip at a time", out["reply_text"])
        self.assertEqual(self.recodes.calls, [])


# ------------------------------------------------------------ offset / poll

class TestOffsetHandling(AgentTestCase):
    def _poll_ctx(self, batches):
        transport = FakeTransport(batches)
        return transport, self.ctx

    def test_batch_processed_once_offset_advances(self):
        transport, _ = self._poll_ctx([
            [make_update(101, "what is the status?"),
             make_update(102, "what is the code for corners?"),
             make_update(103, "hello there")]])
        summary = ta.poll_once(transport, self.ctx)
        self.assertEqual(summary, {"updates": 3, "handled": 3,
                                   "duplicates": 0,
                                   "actions": ["answered", "answered",
                                               "escalated_to_agent"]})
        state = ta.load_state(self.state_path)
        self.assertEqual(state["next_offset"], 104)
        self.assertEqual(len(self.sender.calls), 3)

    def test_redelivery_is_deduped_never_replied_twice(self):
        batch = [make_update(101, "what is the status?"),
                 make_update(102, "what is the code for corners?")]
        transport, _ = self._poll_ctx([list(batch), list(batch)])
        ta.poll_once(transport, self.ctx)
        summary = ta.poll_once(transport, self.ctx)
        self.assertEqual(summary["duplicates"], 2)
        self.assertEqual(summary["handled"], 0)
        self.assertEqual(len(self.sender.calls), 2)  # no second replies

    def test_crash_between_reply_and_offset_persist_loses_nothing(self):
        # Handle update 101 via process_update, then simulate a crash
        # by deleting the state file's offset advance: re-deliver the
        # same update with the state rolled back to before it.
        update = make_update(101, "what is the status?")
        state = ta.load_state(self.state_path)
        ta.process_update(self.ctx, None, state, update)
        # Crash: state file still says next_offset None (simulate by
        # resetting it) but the log already has the inbound entry.
        ta.save_state(self.state_path, ta._empty_state())
        state2 = ta.load_state(self.state_path)
        action, handled = ta.process_update(self.ctx, None, state2, update)
        self.assertEqual(action, "duplicate_skipped")
        self.assertFalse(handled)
        self.assertEqual(len(self.sender.calls), 1)

    def test_offset_never_moves_backwards(self):
        state = ta.load_state(self.state_path)
        state["next_offset"] = 300
        state["last_seen_update_id"] = 299
        ta.save_state(self.state_path, state)
        action, handled = ta.process_update(
            self.ctx, None, state, make_update(250, "what is the status?"))
        self.assertEqual(action, "duplicate_skipped")
        self.assertEqual(state["next_offset"], 300)

    def test_long_poll_parameters(self):
        transport, _ = self._poll_ctx([[]])
        ta.poll_once(transport, self.ctx)
        call = transport.calls[0]
        self.assertEqual(call["timeout"], 10)      # long polling, not 0
        # 18 Dec 2026 evening: setup spikes exceeded the 35 s slack
        # that fixed the afternoon rc=28 run. Hold 10 with a 90 s
        # adaptive setup allowance keeps 80 s of nominal slack.
        self.assertGreaterEqual(
            ta.POLL_CLIENT_TIMEOUT - ta.POLL_TIMEOUT, 80)
        self.assertEqual(call["limit"], 100)
        self.assertEqual(call["offset"], None)     # first poll: no offset
        ta.poll_once(transport, self.ctx)
        # second poll passes the persisted offset (still None: no updates)
        self.assertEqual(transport.calls[1]["offset"], None)

    def test_quiet_poll_invokes_nothing(self):
        transport, _ = self._poll_ctx([[]])
        summary = ta.poll_once(transport, self.ctx)
        self.assertEqual(summary["updates"], 0)
        self.assertEqual(len(self.sender.calls), 0)
        self.assertEqual(msglog.load_log(self.log_path), [])

    def test_poison_message_advances_offset_no_loop(self):
        # H1 (security review 2 Dec 2026): a token-shaped message used
        # to raise inside the log write, so the offset never advanced
        # and the same update was re-fetched and crashed forever.
        poison = "here is my token 123456:ABCdefGHIjklMNOpqrsTUVwxyz1234567890"
        transport, _ = self._poll_ctx([
            [make_update(201, poison)], [make_update(201, poison)]])
        summary = ta.poll_once(transport, self.ctx)
        self.assertEqual(summary["updates"], 1)
        self.assertEqual(summary["handled"], 1)
        self.assertEqual(len(self.sender.calls), 1)
        entries = msglog.load_log(self.log_path)
        self.assertTrue(all("123456:" not in (e.get("text") or "")
                            for e in entries))
        self.assertTrue(any("<redacted-token>" in (e.get("text") or "")
                            for e in entries))
        state = ta.load_state(self.state_path)
        self.assertEqual(state["next_offset"], 202)
        # Re-delivery is a duplicate, not a second crash or reply.
        summary2 = ta.poll_once(transport, self.ctx)
        self.assertEqual(summary2["duplicates"], 1)
        self.assertEqual(len(self.sender.calls), 1)

    def test_poll_once_survives_handler_exception(self):
        # One bad update must never abort the batch: the error is
        # recorded, the offset advances past it, later updates still
        # get handled.
        real_process = ta.process_update

        def flaky(ctx, transport, state, update):
            if update.get("update_id") == 201:
                raise RuntimeError("boom")
            return real_process(ctx, transport, state, update)

        transport, _ = self._poll_ctx([
            [make_update(201, "what is the status?"),
             make_update(202, "what is the code for corners?")]])
        with mock.patch.object(ta, "process_update", side_effect=flaky):
            summary = ta.poll_once(transport, self.ctx)
        self.assertEqual(summary["updates"], 2)
        self.assertEqual(summary["handled"], 1)
        self.assertIn("error", summary["actions"])
        self.assertEqual(len(self.sender.calls), 1)
        state = ta.load_state(self.state_path)
        self.assertEqual(state["next_offset"], 203)
        entries = msglog.load_log(self.log_path)
        self.assertTrue(any(e["action"] == "error" and "boom" in e["note"]
                            for e in entries))


# ---------------------------------------------------------------- logging

class TestLogging(AgentTestCase):
    def test_every_inbound_and_reply_is_logged_with_schema(self):
        for uid, text in ((301, "what is the status?"),
                          (302, "please re-book goals"),
                          (303, "hello there")):
            ta.handle_message(self.ctx, make_update(uid, text))
        entries = msglog.load_log(self.log_path)
        self.assertEqual(len([e for e in entries
                              if e["kind"] == "inbound"]), 3)
        self.assertEqual(len([e for e in entries
                              if e["kind"] == "reply"]), 3)
        for entry in entries:
            for field in msglog.REQUIRED_FIELDS:
                self.assertIn(field, entry, entry)
            self.assertEqual(entry["schema_version"], 1)
        replies = [e for e in entries if e["kind"] == "reply"]
        self.assertTrue(all(e["reply_message_ids"] for e in replies))
        self.assertTrue(all(e["reply_status"] == "SENT" for e in replies))

    def test_foreign_chat_logged_no_reply(self):
        out = self.handle(310, "what is the status?", chat_id=OTHER_CHAT)
        self.assertEqual(out["action"], "ignored_foreign_chat")
        self.assertEqual(len(self.sender.calls), 0)
        self.assertEqual(
            self.log_entries(kind="inbound")[0]["action"],
            "ignored_foreign_chat")

    def test_non_text_update_logged_no_reply(self):
        update = {"update_id": 311, "message": {
            "message_id": 311,
            "chat": {"id": PETER_CHAT, "type": "private"},
            "from": {"id": PETER_CHAT, "first_name": "Peter"},
            "photo": [{"file_id": "abc"}]}}
        out = ta.handle_message(self.ctx, update)
        self.assertEqual(out["action"], "ignored_non_text")
        self.assertEqual(len(self.sender.calls), 0)

    def test_log_redacts_token_shaped_text(self):
        # H1 (security review 2 Dec 2026): the log REDACTS token-shaped
        # text instead of refusing the entry — refusing bricked the
        # poller in a crash loop (offset never advanced past the entry).
        token = "123456:A" "BCdefGHIjklMNOpqrsTUVwxyz1234567890"
        entry = msglog.new_entry(
            kind="inbound", text="here is %s" % token, action="x")
        written = msglog.append_log(self.log_path, entry)
        self.assertNotIn(token, written["text"])
        self.assertIn("<redacted-token>", written["text"])
        self.assertIn("token-shaped text redacted in: text",
                      written["note"])
        stored = msglog.load_log(self.log_path)
        self.assertEqual(len(stored), 1)
        self.assertNotIn(token, json.dumps(stored))

    def test_unknown_expected_chat_id_refuses_everything(self):
        # M3 (security review 2 Dec 2026): with no allowlist the agent
        # must fail closed — any stranger could otherwise get answers.
        ctx = ta.AgentContext(
            runs_dir=self.runs_dir, log_path=self.log_path,
            state_path=self.state_path, approvals_path=self.approvals_path,
            expected_chat_id=None, sender=self.sender,
            recodes_runner=self.recodes, today_fn=lambda: TODAY)
        out = ta.handle_message(ctx, make_update(310, "what is the status?"))
        self.assertEqual(out["action"], "ignored_foreign_chat")
        self.assertEqual(len(self.sender.calls), 0)

    def test_escalation_log_redacts_token(self):
        # L4 (security review 2 Dec 2026): the escalation JSONL gets
        # the same redaction as the message log.
        token = "123456:A" "BCdefGHIjklMNOpqrsTUVwxyz1234567890"
        ta.log_escalation(self.log_path, 320, "Peter (@peter)",
                          "my token is %s help" % token, "unknown")
        path = os.path.join(self.hidden, "telegram_agent_escalations.jsonl")
        with open(path, encoding="utf-8") as f:
            record = json.loads(f.read())
        self.assertNotIn(token, json.dumps(record))
        self.assertIn("<redacted-token>", record["text"])


# ---------------------------------------------------------------- answers

class TestAnswers(AgentTestCase):
    def test_pinned_run_date_survives_wat_midnight_rollover(self):
        # Regression (CI run 415, 12 Dec 2026): the suite was imported
        # before WAT midnight and reached these tests after it, so the
        # wall-clock run date no longer matched the fixture folder and
        # 8 answer/rebook tests failed. The injected today_fn must win
        # over the wall clock.
        with mock.patch.object(ta, "today_wat",
                               return_value="2099-01-01"):
            out = self.handle(400, "what is the status?")
        self.assertIn("13 PASS, 0 FAIL", out["reply_text"])

    def test_status_answer_from_checklist(self):
        out = self.handle(401, "what is the status?")
        self.assertIn("13 PASS, 0 FAIL", out["reply_text"])
        self.assertIn("rep-deliver): PASS", out["reply_text"])

    def test_code_answer(self):
        out = self.handle(402, "what is the code for corners?")
        self.assertIn("QNBF9J", out["reply_text"])

    def test_fixture_answer(self):
        out = self.handle(403, "what is the pick for Arnett Gardens?")
        self.assertIn("1X2 Home @ 1.64", out["reply_text"])
        self.assertIn("confidence 77%", out["reply_text"])

    def test_fixture_no_bet_reason(self):
        out = self.handle(404, "what is the pick for SRL United?")
        self.assertIn("No bet — srl", out["reply_text"])

    def test_unknown_fixture_names_what_is_missing(self):
        out = self.handle(405, "what is the pick for Zanzibar Rovers?")
        self.assertIn("can't find", out["reply_text"])

    def test_withheld_answer_when_nothing_withheld(self):
        out = self.handle(406, "why was the board withheld?")
        self.assertIn("was not withheld", out["reply_text"])

    def test_withheld_answer_names_failing_checks(self):
        with open(os.path.join(self.run_dir,
                               "withheld_%s.json" % TODAY), "w") as f:
            json.dump({"failing_checks": ["an-dnb", "an-rule21"]}, f)
        out = self.handle(407, "why was the board withheld?")
        self.assertIn("WITHHELD", out["reply_text"])
        self.assertIn("an-dnb", out["reply_text"])

    def test_missing_run_folder_says_so(self):
        os.rename(self.run_dir, self.run_dir + "_gone")
        out = self.handle(408, "what is the status?")
        self.assertIn("Missing from the run folder", out["reply_text"])
        self.assertIn("checklist.json", out["reply_text"])


class TestResend(AgentTestCase):
    def test_resend_uses_new_ledger_artifact(self):
        out = self.handle(501, "please re-send the codes")
        self.assertEqual(out["action"], "resent_codes")
        self.assertEqual(len(self.sender.calls), 1)
        call = self.sender.calls[0]
        self.assertEqual(call["artifact"], "codes_text_resend:501")
        self.assertNotEqual(call["artifact"], "codes_text")
        self.assertIn("PP9ZWE", call["text"])

    def test_two_resends_never_share_an_artifact(self):
        self.handle(502, "please re-send the codes")
        self.handle(503, "please re-send the codes")
        artifacts = [c["artifact"] for c in self.sender.calls]
        self.assertEqual(len(set(artifacts)), 2)

    def test_approval_is_recorded_not_acted_on(self):
        out = self.handle(504, "Approved, go ahead")
        self.assertEqual(out["action"], "approval_recorded")
        self.assertEqual(self.recodes.calls, [])
        approvals = [json.loads(line) for line in
                     open(self.approvals_path, encoding="utf-8")]
        self.assertEqual(len(approvals), 1)
        self.assertIn("Approved", approvals[0]["text"])


class TestChatIdLoading(unittest.TestCase):
    @requires_fixture("live_files")
    def test_env_chat_id_wins_over_missing_file(self):
        # TELEGRAM_CHAT_ID is an identifier, not a secret; setting it
        # in the process env is how goat_env prefers it, and the
        # agent reads it through goat_env only.
        old = os.environ.get("TELEGRAM_CHAT_ID")
        os.environ["TELEGRAM_CHAT_ID"] = "424242"
        try:
            self.assertEqual(
                ta.load_expected_chat_id("/nonexistent/telegram.json"),
                424242)
        finally:
            if old is None:
                os.environ.pop("TELEGRAM_CHAT_ID", None)
            else:
                os.environ["TELEGRAM_CHAT_ID"] = old

    def test_json_file_fallback_and_missing(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "telegram.json")
            # Point goat_env at an EMPTY .env so the real project .env
            # (and any TELEGRAM_CHAT_ID in it) cannot affect this test.
            empty_env = os.path.join(d, ".env")
            open(empty_env, "w").close()
            old_chat = os.environ.pop("TELEGRAM_CHAT_ID", None)
            old_file = os.environ.get("GOAT_ENV_FILE")
            os.environ["GOAT_ENV_FILE"] = empty_env
            try:
                self.assertIsNone(ta.load_expected_chat_id(path))
                with open(path, "w", encoding="utf-8") as f:
                    json.dump({"chat_id": 777}, f)
                self.assertEqual(ta.load_expected_chat_id(path), 777)
            finally:
                if old_chat is not None:
                    os.environ["TELEGRAM_CHAT_ID"] = old_chat
                if old_file is None:
                    os.environ.pop("GOAT_ENV_FILE", None)
                else:
                    os.environ["GOAT_ENV_FILE"] = old_file


# ------------------------------------------------------------- reply path

class TestReplyPath(unittest.TestCase):
    def test_split_respects_4096_utf16_and_surrogates(self):
        # Short lines: split only on line boundaries; joining chunks
        # with the lost newline reconstructs the original exactly.
        text = ("hello world, this is a line\n" * 600)
        chunks = ta.split_text(text)
        self.assertTrue(len(chunks) > 1)
        self.assertTrue(all(ta.utf16_len(c) <= 4096 for c in chunks))
        self.assertTrue(all(chunks))
        self.assertEqual("\n".join(chunks) + "\n", text)
        # One over-long line: hard-split pieces join back exactly and
        # never split a surrogate pair (emoji is 2 UTF-16 units).
        long_line = "word " * 900 + "😀" * 50
        pieces = ta.split_text(long_line)
        self.assertTrue(all(ta.utf16_len(p) <= 4096 for p in pieces))
        self.assertEqual("".join(pieces), long_line)
        for piece in pieces:
            piece.encode("utf-16-le").decode("utf-16-le")

    def test_message_id_zero_is_ambiguous_not_delivered(self):
        live = ta.LiveTransport.__new__(ta.LiveTransport)

        class FakeST:
            @staticmethod
            def setup_allowance_seconds():
                return 45

            @staticmethod
            def api_post_json(method, payload, timeout=60,
                              connect_timeout=None):
                return {"message_id": 0}

        live._st = FakeST()
        with self.assertRaises(ta.AmbiguousSend):
            live.send_message(PETER_CHAT, "hello")

    def test_split_text_matches_sender_algorithm_on_codes(self):
        # The codes text must never be split inside a code: the sender
        # refuses that (delivery_ledger.split_text_safe); the agent's
        # own split is line-based, so a code line is never broken.
        text = "Strongest 5: PP9ZWE\nCorners: QNBF9J\n" * 200
        chunks = ta.split_text(text)
        for chunk in chunks:
            for line in chunk.splitlines():
                self.assertTrue(line.endswith("PP9ZWE")
                                or line.endswith("QNBF9J"))


class TestAdaptivePollBudget(AgentTestCase):
    """18 Dec 2026 evening: rc=28 returned after the 35 s slack fix.

    The call plan must adapt to measured setup, shrink the server
    hold near the hard deadline, and never plan a client timeout
    past the remaining budget.
    """

    def test_plan_caps_client_and_connect_to_budget(self):
        plan = ta.plan_poll_call(budget_seconds=60,
                                 setup_allowance=90)
        self.assertEqual(plan["hold"], 1)
        self.assertEqual(plan["client_timeout"], 60)
        self.assertEqual(plan["connect_timeout"], 60)

    def test_plan_full_budget_uses_short_hold_and_allowance(self):
        plan = ta.plan_poll_call(budget_seconds=285,
                                 setup_allowance=90)
        self.assertEqual(plan["hold"], 10)
        self.assertEqual(plan["client_timeout"], 100)
        self.assertEqual(plan["connect_timeout"], 90)

    def test_plan_refuses_tiny_budget(self):
        self.assertIsNone(ta.plan_poll_call(budget_seconds=10,
                                            setup_allowance=45))

    def test_live_transport_passes_adaptive_caps(self):
        captured = {}

        class FakeST:
            @staticmethod
            def setup_allowance_seconds():
                return 90

            @staticmethod
            def api_get(method, timeout=None, query=None,
                        connect_timeout=None):
                captured.update(method=method, timeout=timeout,
                                query=query,
                                connect_timeout=connect_timeout)
                return []

        transport = ta.LiveTransport()
        transport._st = FakeST()
        self.assertEqual(
            transport.get_updates(offset=7, budget_seconds=60), [])
        self.assertEqual(captured["query"]["timeout"], 1)
        self.assertEqual(captured["timeout"], 60)
        self.assertEqual(captured["connect_timeout"], 60)


class TestPollWindowTransportRetry(AgentTestCase):
    """17 Dec 2026: curl rc=23/rc=28 killed whole poll windows.

    One transport error must not end the window: retry with backoff
    inside the window, succeed, and report the error count. Terminal
    errors (401/403) still fail at once.
    """

    def _flaky(self, failures, kind="transport"):
        import send_telegram as st
        outer = self

        class Flaky(FakeTransport):
            def get_updates(self, **kw):
                if failures[0] > 0:
                    failures[0] -= 1
                    raise st.TelegramError(
                        "curl failed (rc=28) calling the Bot API",
                        kind=kind)
                return []
        return Flaky([])

    def test_transport_error_retries_inside_window(self):
        transport = self._flaky([2])
        with mock.patch.object(ta.time, "sleep", lambda s: None):
            total = ta.poll_window(transport, self.ctx, window_seconds=0)
        self.assertEqual(total["updates"], 0)
        self.assertEqual(total["transport_errors"], 2)

    def test_retry_budget_stays_inside_hard_deadline(self):
        import send_telegram as st
        clock = [0.0]
        budgets = []

        class AlwaysDown(FakeTransport):
            def get_updates(self, **kw):
                budgets.append(kw.get("budget_seconds"))
                clock[0] += 30
                raise st.TelegramError(
                    "curl failed (rc=28) calling the Bot API",
                    kind="transport")

        def fake_sleep(seconds):
            clock[0] += seconds

        with mock.patch.object(ta.time, "monotonic",
                               lambda: clock[0]), \
                mock.patch.object(ta.time, "sleep", fake_sleep):
            with self.assertRaises(st.TelegramError):
                ta.poll_window(AlwaysDown([]), self.ctx,
                               window_seconds=10)
        self.assertTrue(budgets)
        self.assertTrue(all(b is not None and b <= 55
                            for b in budgets))
        self.assertLessEqual(clock[0], 55 + 30)

    def test_terminal_error_fails_at_once(self):
        import send_telegram as st
        transport = self._flaky([1], kind="terminal")
        with mock.patch.object(ta.time, "sleep", lambda s: None):
            with self.assertRaises(st.TelegramError):
                ta.poll_window(transport, self.ctx, window_seconds=0)


if __name__ == "__main__":
    unittest.main()
