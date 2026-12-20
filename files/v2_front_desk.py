"""GOAT v2 front desk core, Telegram first, live. Token stays in
the secure runtime, never in chat, code, or state.

Access is by user id, never chat id alone. Run and config tiers
need a single use confirm bound to the asking user and a hash of
command plus arguments. Codes load only. State persists to one
JSON file so offset and rate counters survive a restart.
"""
import hashlib
import re
import secrets
import json
import os
import tempfile
import time
from datetime import datetime
from zoneinfo import ZoneInfo

WAT = ZoneInfo("Africa/Lagos")
READ = {"status", "today", "yesterday", "picks", "report", "fixtures",
        "coverage", "errors", "cost", "book"}
RUN = {"run", "scrape", "resolve", "analyze"}
CONFIG = {"config"}
LIMITS = {"read": (20, 60), "run": (3, 3600), "confirm": (5, 600),
          "unknown": (5, 3600)}


def wat_date(epoch):
    return datetime.fromtimestamp(epoch, WAT).date().isoformat()


def wat_stamp(epoch):
    return datetime.fromtimestamp(epoch, WAT).strftime("%Y-%m-%d %H:%M WAT")


class FrontDesk:
    def __init__(self, state_path, readers=(), admins=(), clock=time.time):
        self.state_path = state_path
        self.readers, self.admins = set(readers), set(admins)
        self.clock = clock
        self.state = self._load()

    def _load(self):
        if os.path.exists(self.state_path):
            with open(self.state_path) as fh:
                return json.load(fh)
        return {"offset": 0, "handled": {}, "dead_letter": [],
                "rate": {}, "confirms": {}, "heartbeat": {}}

    def _save(self):
        directory = os.path.dirname(os.path.abspath(self.state_path))
        fd, tmp = tempfile.mkstemp(dir=directory)
        with os.fdopen(fd, "w") as fh:
            json.dump(self.state, fh, sort_keys=True)
        os.replace(tmp, self.state_path)

    def _rate_ok(self, key, kind):
        limit, window = LIMITS[kind]
        now = self.clock()
        hits = [t for t in self.state["rate"].get(key, []) if now - t < window]
        self.state["rate"][key] = hits
        if len(hits) >= limit:
            return False
        hits.append(now)
        return True

    def role(self, user_id):
        if user_id in self.admins:
            return "admin"
        if user_id in self.readers:
            return "reader"
        return None

    def handle(self, update_id, user_id, command, args=""):
        """Idempotent by update id. Offset advances only after success
        or a dead letter write, never before."""
        if str(update_id) in self.state["handled"]:
            return dict(self.state["handled"][str(update_id)], replayed=True)
        try:
            result = self._dispatch(user_id, command, args)
        except Exception as exc:  # dead letter, then advance
            self.state["dead_letter"].append(
                {"update_id": update_id, "error": type(exc).__name__})
            result = {"ok": False, "reply": "That failed and was logged."}
        self.state["handled"][str(update_id)] = result
        self.state["offset"] = max(self.state["offset"], update_id + 1)
        self._save()
        return result

    def _dispatch(self, user_id, command, args):
        lowered = (command + " " + args).lower()
        if any(w in lowered for w in ("token", "password", "api_key",
                                      "apikey", "secret", "stake",
                                      "wager", "bet amount")):
            return {"ok": False,
                    "reply": "Secrets and stakes never go through chat."}
        role = self.role(user_id)
        if role is None:
            if not self._rate_ok("unknown:" + str(user_id), "unknown"):
                return {"ok": False, "reply": ""}
            return {"ok": False, "reply": "Not allowed."}
        if command in READ:
            if not self._rate_ok("read:" + str(user_id), "read"):
                return {"ok": False, "reply": "Slow down, try again shortly."}
            if command == "book":
                code = args.strip()
                if not re.fullmatch(r"[A-Za-z0-9-]{4,32}", code):
                    return {"ok": False, "reply": "Code not recognised."}
                return {"ok": True, "reply": "Load link only for code " + code
                        + ". No stake is placed from chat.",
                        "load_only": True}
            return {"ok": True, "reply": command + " for " + wat_date(self.clock())
                    + " (" + wat_stamp(self.clock()) + ")"}
        if command in RUN or command in CONFIG:
            if role != "admin":
                return {"ok": False, "reply": "Not allowed for your role."}
            if command in RUN and not self._rate_ok("run:" + str(user_id), "run"):
                return {"ok": False, "reply": "Run limit reached for this hour."}
            token = secrets.token_hex(8)
            self.state["confirms"][token] = {
                "user_id": user_id, "command": command, "args": args,
                "expires": self.clock() + 60, "used": False}
            return {"ok": True, "needs_confirm": token,
                    "reply": "Confirm " + command + " " + args + " for "
                             + wat_date(self.clock()) + " WAT within 60 seconds."}
        return {"ok": False, "reply": "Unknown command."}

    def confirm(self, user_id, token):
        if not self._rate_ok("confirm:" + str(user_id), "confirm"):
            self._save()
            return {"ok": False, "reply": "Confirm limit reached."}
        entry = self.state["confirms"].get(token)
        if entry is None or entry["used"]:
            self._save()
            return {"ok": False, "reply": "Confirm not valid."}
        if entry["user_id"] != user_id:
            self._save()
            return {"ok": False, "reply": "Confirm belongs to another user."}
        if self.clock() > entry["expires"]:
            self._save()
            return {"ok": False, "reply": "Confirm expired, nothing ran."}
        entry["used"] = True
        self._save()
        return {"ok": True, "ran": entry["command"], "args": entry["args"]}

    def stamp_poll(self, success):
        if success:
            self.state["heartbeat"]["last_poll"] = wat_stamp(self.clock())
            self._save()

    def stamp_send(self, success):
        if success:
            self.state["heartbeat"]["last_send"] = wat_stamp(self.clock())
            self._save()
