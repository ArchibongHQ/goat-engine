#!/usr/bin/env python3
"""Scripted saved-cron sync (Slice 7, 15 Dec 2026).

Repo cron bodies are the reviewed source; the saved (live goal)
copies drift when a merged cron wording change is never applied.
This syncs BODY only: the live frontmatter (device, locale,
delivery routing) is preserved byte for byte, and a body is only
written when name and schedule already match on both sides.
Repo-only and saved-only bodies are refused (restoring or
retiring either side needs a fresh decision, see
crons/RECONCILIATION.md), as are name, id and schedule mismatches
and unparseable frontmatter. The one exception is an exact,
unexpired reconciliation allowlist entry bound to the job id,
canonical schedule and expected enabled state, with a named
owner, reason and review date; repo-only history is accepted
only while disabled. Expired, unlisted, malformed, duplicate-key
or identity-mismatched entries refuse as before, as does any
frontmatter with a duplicated top-level or schedule key, any
frontmatter whose keys are not plain canonical spelling (quoted,
explicit, tagged, anchored, escaped or case-variant identity
keys read as absent here while another YAML reader acts on
them), any identity value this reader cannot see (an alias,
block scalar, anchored or tagged container, empty scalar,
indented continuation, or a flow or quoted value left open to
continue on a later line at any indentation, where the same
first line on both sides can resolve to different state
elsewhere), and any repo and saved
pair whose enabled states differ.
Flat and nested schedule frontmatter canonicalise to the same key
only when kind, time, timezone, interval and anchor all match.
The nested schedule block is read whole, past blank and comment
lines and at any indent, so no stated time is truncated away.
The main pipeline body must carry
every required step in order (corrected AI Mode gate wording,
endpoint re-attach, enrichment
refresh, story slim, preflight-story, batch split, merge,
Arbiter producer, endpoint unavailable-reasons producer,
endpoint census, engine self-check,
validation gate,
suite gate, booking, Telegram and WhatsApp delivery, Feeling
Lucky guard); a repo body that drops
a step the saved body carries is refused, never synced over it.
A repo main-pipeline file carrying a real chat or device UUID is
refused as contamination: delivery routing lives only in the
saved frontmatter this sync preserves, never in the repo body.
Dry-run by default; --apply writes atomically, then re-reads the
saved file and proves frontmatter, enabled state, schedule and
body hash read back exactly before reporting success.

Usage:
    python3 sync_saved_crons.py [--repo-crons DIR] [--saved-crons DIR]
                                [--apply] [--json]
Exit 0 when every body is in sync or was synced and read back,
2 when a refusal or a pending update remains (dry-run), 1 on
error. Unaccepted repo-only and saved-only drift counts as a
refusal; accepted allowlist rows are printed by name and stop
being accepted on their review date.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_REPO = os.path.join(os.path.dirname(HERE), "crons")
DEFAULT_SAVED = os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/crons")
SECTIONS = ("daily", "hourly", "minutely", "weekly")


def _split(text):
    """(frontmatter, body) or (None, None) when unparseable."""
    if not text.startswith("---\n"):
        return None, None
    end = text.find("\n---\n", 4)
    if end < 0:
        return None, None
    return text[:end + 5], text[end + 5:]


def _field(frontmatter, name):
    for line in (frontmatter or "").splitlines():
        if line.startswith(name + ":"):
            return line.split(":", 1)[1].strip()
    return None


def _duplicate_keys(frontmatter):
    """Duplicated top-level or nested schedule keys, sorted.

    YAML readers disagree on duplicate keys (first wins here,
    last wins elsewhere), so a duplicated enabled, id or schedule
    key can hide the state another reader would act on. Any
    duplicate refuses; nothing is read first-wins or last-wins.
    """
    seen = set()
    duplicates = set()
    in_schedule = False
    # Plain, single or double quoted, space before colon and
    # explicit "? key" spellings are the same YAML key.
    key_pattern = (
        r"(?:\?\s+[\"']?([A-Za-z0-9_-]+)[\"']?\s*(?::|$)"
        r"|[\"']?([A-Za-z0-9_-]+)[\"']?\s*:)")
    for line in (frontmatter or "").splitlines():
        top = re.match(r"^" + key_pattern, line)
        if top:
            key = top.group(1) or top.group(2)
            if key in seen:
                duplicates.add(key)
            seen.add(key)
            in_schedule = key == "schedule"
            continue
        if in_schedule:
            nested = re.match(r"^\s+" + key_pattern, line)
            if nested:
                key = "schedule." + (nested.group(1) or nested.group(2))
                if key in seen:
                    duplicates.add(key)
                seen.add(key)
            elif line.strip() and not line.strip().startswith("#") \
                    and line.strip() != "---" \
                    and not re.match(r"^\s*:", line):
                # An explicit key value line, a blank line, a
                # comment line and a marker line all keep the
                # block open: a nested key after any of them is
                # still schedule state, duplicate included.
                in_schedule = False
    return sorted(duplicates)


IDENTITY_KEYS = ("enabled", "id", "name", "schedule", "timezone")
SCHEDULE_KEYS = ("kind", "time", "timezone", "every", "dow", "at")


def _incomplete_identity_value(text):
    """True when a flow or quoted value continues past its line.

    Flow collections and quoted scalars may continue on the
    next line at zero indentation, where the continuation can
    look like a plain top-level key (``time: *a}`` under
    ``schedule: {kind: daily,``). This reader compares only
    the first line, so the same first line on both sides can
    hide a differing time, alias or id in the continuation.
    A value balanced and closed on its own line is complete.
    """
    if text[:1] in ("\"", "'"):
        quote = text[0]
        index = 1
        while index < len(text):
            char = text[index]
            if quote == '"' and char == "\\":
                index += 2
                continue
            if char == quote:
                if quote == "'" and text[index + 1:index + 2] \
                        == "'":
                    index += 2
                    continue
                return False
            index += 1
        return True
    if text[:1] in "{[":
        stack = []
        quote = None
        index = 0
        while index < len(text):
            char = text[index]
            if quote == '"' and char == "\\":
                index += 2
                continue
            if quote:
                if char == quote:
                    if quote == "'" and \
                            text[index + 1:index + 2] == "'":
                        index += 2
                        continue
                    quote = None
            elif char in ("\"", "'"):
                quote = char
            elif char in "{[":
                stack.append(char)
            elif char in "}]":
                if not stack or (stack[-1] == "{") != \
                        (char == "}"):
                    return True
                stack.pop()
            index += 1
        return bool(stack or quote)
    return False


def _opaque_identity_value(value, allow_empty=False):
    """True when an identity value is not visible on its line.

    Alias (``*a``), block scalar (``|`` or ``>``), a value made
    only of anchor or tag tokens (``&s``, ``!!map``) whose node
    sits in the indented block below, an alias inside a flow
    mapping, a flow or quoted value left open to continue on a
    later line at any indentation, and an empty or
    comment-only scalar all carry the same token on both sides
    while a YAML reader resolves the real enabled state, id or
    schedule from elsewhere. Anchored or tagged scalars with
    the value stated inline (``&a false``, ``!!bool false``)
    stay visible and are compared as written. ``allow_empty``
    is for the nested schedule header only, and even there a
    comment-only value refuses, because this reader would take
    the comment as a flat schedule and never reach the nested
    block.
    """
    text = (value or "").strip()
    if not text:
        return not allow_empty
    if text.startswith("#"):
        return True
    # Strip anchor and tag prefixes; what remains must be the
    # stated value itself.
    while True:
        prefix = re.match(r"^(?:&[^\s\[\]{},]+|![^\s\[\]{},]*)"
                          r"(?:\s+(.*))?$", text, re.DOTALL)
        if not prefix:
            break
        text = (prefix.group(1) or "").strip()
        if not text or text.startswith("#"):
            return True
    if re.match(r"^\*[^\s\[\]{},#]+(?:\s+#.*)?$", text):
        return True
    if re.match(r"^[|>](?:[+-][1-9]?|[1-9][+-]?)?"
                r"(?:\s+#.*)?$", text):
        return True
    if text[:1] in "{[" and re.search(
            r"[{\[,:?]\s*\*[^\s\[\]{},#]+", text):
        return True
    if _incomplete_identity_value(text):
        return True
    return False


def _noncanonical_keys(frontmatter):
    """Frontmatter this reader cannot see exactly, sorted.

    This reader only sees plain ``key:`` lines with the value
    stated on the same line. A quoted, explicit ``? key``,
    tagged, anchored, unicode-escaped or case-variant identity
    key therefore reads as absent, and the same spelling on
    both sides compares equal (None against None) even when the
    live enabled state, id or schedule differs. An opaque
    identity value (alias, block scalar, anchored or tagged
    container, empty scalar, indented continuation, or a flow
    or quoted value continuing past its line, at zero
    indentation included) hides the same way behind an
    identical first line. Another YAML reader
    acts on that differing state, so either refuses instead of
    being read partially. Nested schedule lines get the same
    rule, as does an identity key indented outside the schedule
    block, where a uniformly indented mapping would hide it the
    same way.
    """
    bad = set()
    in_schedule = False
    schedule_flat = False
    # Identity scalar whose value an indented line would extend
    # (block content, plain or quoted continuation, list item).
    continuation_of = None
    lines = (frontmatter or "").splitlines()
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped == "---" and index in (0, len(lines) - 1):
            # Only the opening and closing delimiters. A marker
            # line inside the block, indented or with trailing
            # space, is content this reader cannot see whole:
            # skipping it truncated the schedule stated after
            # it and compared the remainder as in sync.
            continue
        top = re.match(r"^([A-Za-z0-9_-]+):(.*)$", line)
        if top:
            key, value = top.group(1), top.group(2)
            if key.lower() in IDENTITY_KEYS \
                    and key not in IDENTITY_KEYS:
                bad.add(key)
            if key in IDENTITY_KEYS and _opaque_identity_value(
                    value, allow_empty=key == "schedule"):
                bad.add(key)
            in_schedule = key == "schedule"
            schedule_flat = in_schedule and bool(value.strip())
            continuation_of = (
                key if key in IDENTITY_KEYS
                and key != "schedule" else None)
            continue
        if not line[0].isspace():
            # Quoted, explicit, tagged, anchored, escaped, flow
            # mapping or any other non-plain top-level key line.
            bad.add(stripped.split(":", 1)[0].strip())
            in_schedule = False
            schedule_flat = False
            continuation_of = None
            continue
        nested = re.match(r"^\s+([A-Za-z0-9_-]+):(.*)$", line)
        if schedule_flat:
            # Indented lines under a flat schedule value are a
            # folded continuation this reader never compares.
            bad.add("schedule")
        elif in_schedule:
            if not nested:
                bad.add("schedule." + stripped.split(":", 1)[0]
                        .strip())
            else:
                key, value = nested.group(1), nested.group(2)
                if key.lower() in SCHEDULE_KEYS \
                        and key not in SCHEDULE_KEYS:
                    bad.add("schedule." + key)
                if _opaque_identity_value(
                        value,
                        allow_empty=key not in SCHEDULE_KEYS):
                    bad.add("schedule." + key)
                continuation_of = "schedule." + key
        elif continuation_of:
            bad.add(continuation_of)
        elif re.search(r"\b(%s)\b\s*:" % "|".join(IDENTITY_KEYS),
                       stripped, re.IGNORECASE):
            bad.add(stripped.split(":", 1)[0].strip())
    return sorted(bad)


def _normalise_time(value):
    """HH:MM or HH:MM:SS to zero-padded HH:MM:SS, else verbatim."""
    match = re.fullmatch(r"(\d{1,2}):(\d{2})(?::(\d{2}))?",
                         (value or "").strip())
    if not match:
        return (value or "").strip()
    return "%02d:%s:%s" % (int(match.group(1)), match.group(2),
                            match.group(3) or "00")


def _canonical_schedule(parts):
    return "|".join("%s=%s" % (key, parts[key])
                    for key in sorted(parts)) or None


def _schedule_key(frontmatter):
    """Canonical schedule identity, flat or nested frontmatter.

    Flat ``daily@00:05:00`` with a top-level timezone field equals
    nested kind, timezone and time only when every value matches.
    Kind, time, timezone, interval, anchor and weekday are never
    canonicalised away: a real difference still refuses. The
    nested block is read whole: blank and comment lines inside
    it do not end it, and any indent of one space or more is
    nested state, because a YAML reader acts on a time stated
    after either. Reading only two-space lines up to the first
    blank or comment compared a truncated schedule on both
    sides and reported differing times in sync.
    """
    flat = _field(frontmatter, "schedule")
    if flat:
        if "@" not in flat:
            return flat
        kind, rest = flat.split("@", 1)
        parts = {"kind": kind.strip()}
        timezone = _field(frontmatter, "timezone")
        if timezone:
            parts["timezone"] = timezone
        rest = rest.strip()
        if kind == "daily":
            parts["time"] = _normalise_time(rest)
        elif kind == "interval":
            parts["every"] = rest.lower()
        elif kind == "weekly":
            match = re.fullmatch(r"([A-Za-z]{3})-(\d{1,2}:\d{2}"
                                 r"(?::\d{2})?)", rest)
            if not match:
                return flat
            parts["dow"] = match.group(1).title()
            parts["time"] = _normalise_time(match.group(2))
        elif kind == "runonce":
            parts["at"] = rest
        else:
            return flat
        return _canonical_schedule(parts)
    parts = {}
    in_sched = False
    for line in (frontmatter or "").splitlines():
        if line.startswith("schedule:"):
            in_sched = True
            continue
        if in_sched:
            stripped = line.strip()
            if not stripped or stripped.startswith("#") \
                    or stripped == "---":
                # A marker line inside the block does not end
                # it here either. The noncanonical gate refuses
                # that shape; reading past it keeps the stated
                # time visible to every comparison meanwhile.
                # The closing delimiter ends the frontmatter
                # this reader is given, so nothing follows it.
                continue
            if line[:1].isspace() and ":" in line:
                key, value = stripped.split(":", 1)
                value = value.strip()
                if key == "time":
                    value = _normalise_time(value)
                elif key == "every":
                    value = value.lower()
                elif key == "dow":
                    days = [day.strip().title() for day in
                            value.strip("[]").split(",")
                            if day.strip()]
                    value = ",".join(sorted(days))
                parts[key] = value
            else:
                break
    if not parts:
        return None
    timezone = _field(frontmatter, "timezone")
    if timezone and parts.get("timezone") not in (None, timezone):
        parts["timezone_conflict"] = timezone
    return _canonical_schedule(parts)


ALLOWLIST_START = "<!-- cron-sync-allowlist:start -->"
ALLOWLIST_END = "<!-- cron-sync-allowlist:end -->"


ALLOWLIST_KEYS = ("enabled", "id", "schedule", "owner",
                  "review", "reason")
MALFORMED_ALLOWLIST = ("__malformed__", "")


def _allowlist(repo_crons):
    """Exact reconciliation allowlist entries, fail closed.

    Each entry line is: kind | section/name.md | enabled=true or
    false | id=job-id | schedule=canonical;semicolon;joined |
    owner=name | review=YYYY-MM-DD | reason=text, with exactly
    those keys once each. The schedule is the canonical schedule
    key with semicolons standing in for its pipe separators, so
    an entry binds the job identity and timing, not just the
    filename. A malformed line, a duplicated key inside an
    entry, or a duplicated entry voids that entry; a malformed
    line whose entry cannot be identified voids the whole
    allowlist. Nothing malformed is silently skipped.
    """
    path = os.path.join(repo_crons, "RECONCILIATION.md")
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return {}
    start = text.find(ALLOWLIST_START)
    end = text.find(ALLOWLIST_END)
    if start < 0 or end <= start:
        return {}
    entries = {}
    for raw in text[start:end].splitlines():
        line = raw.strip()
        if not line or line == ALLOWLIST_START:
            continue
        fields = ([part.strip() for part in line[2:].split("|")]
                  if line.startswith("- ") else [])
        key = (tuple(fields[:2]) if len(fields) >= 2
               and fields[0] in ("saved-only", "repo-only")
               else MALFORMED_ALLOWLIST)
        values = {}
        malformed = len(fields) != 2 + len(ALLOWLIST_KEYS)
        for field in fields[2:]:
            if "=" not in field:
                malformed = True
                continue
            name, value = field.split("=", 1)
            name, value = name.strip(), value.strip()
            if name in values or name not in ALLOWLIST_KEYS \
                    or not value:
                malformed = True
            values[name] = value
        kind, rel_path = key
        section = rel_path.split("/", 1)[0]
        try:
            review = datetime.date.fromisoformat(values["review"])
        except (KeyError, ValueError):
            review = None
        schedule = values.get("schedule", "").replace(";", "|")
        schedule_parts = schedule.split("|") if schedule else []
        schedule_keys = [part.split("=", 1)[0]
                         for part in schedule_parts
                         if "=" in part]
        valid = (
            not malformed
            and kind in ("saved-only", "repo-only")
            and section in SECTIONS
            and rel_path.endswith(".md")
            and values.get("enabled") in ("true", "false")
            and bool(values.get("id"))
            and len(schedule_keys) == len(schedule_parts)
            and len(set(schedule_keys)) == len(schedule_keys)
            and "kind" in schedule_keys
            and bool(values.get("owner"))
            and bool(values.get("reason"))
            and review is not None)
        entry = None
        if valid:
            entry = {"enabled": values["enabled"],
                     "id": values["id"],
                     "schedule": schedule,
                     "owner": values["owner"],
                     "reason": values["reason"],
                     "review": review}
        entries[key] = entry if key not in entries else None
    return entries


def _allowlist_accepts(row, kind, enabled, entries, today,
                       job_id=None, schedule=None):
    """True only for exact, unexpired, identity-bound drift."""
    if MALFORMED_ALLOWLIST in entries:
        row["allowlist_malformed"] = True
        return False
    entry = entries.get((kind, "%s/%s" % (row["section"],
                                           row["name"])))
    if not entry:
        return False
    row["allowlist_owner"] = entry["owner"]
    row["allowlist_reason"] = entry["reason"]
    row["allowlist_review"] = entry["review"].isoformat()
    if entry["review"] < today:
        row["allowlist_expired"] = True
        return False
    if enabled != entry["enabled"]:
        row["allowlist_enabled_mismatch"] = True
        return False
    if job_id != entry["id"]:
        row["allowlist_id_mismatch"] = True
        return False
    if schedule != entry["schedule"]:
        row["allowlist_schedule_mismatch"] = True
        return False
    if kind == "repo-only" and enabled != "false":
        row["allowlist_enabled_mismatch"] = True
        return False
    return True


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()

# Required steps for the main daily pipeline body. Each step needs
# every marker; order is checked on the step headings where the
# body has them, because summary prose mentions later steps early.
MAIN_PIPELINE_PREFIX = "daily-oracle-pipeline__"
REQUIRED_MAIN_STEPS = (
    # Corrected gate (Peter, 29 Dec 2026): enrichment runs for
    # every acquired fixture, then analysis proceeds with the
    # acquired data and gaps named. The superseded pending-zero
    # hard gate wording must not return to the repo body.
    ("aimode_corrected_gate",
     ("CORRECTED GATE",
      "enrichment must run for every acquired fixture",
      "analysis proceeds with whatever data was acquired",
      "Not publicly available at weight zero",
      "named gaps, not blockers",
      "Never claim pending zero or consumed")),
    # Re-attach runs after the last producer and before analysis,
    # so late producer records reach the bucket the reader marks.
    ("endpoint_reattach",
     ("ENDPOINT RE-ATTACH STEP", "endpoint_reattach.py")),
    # The refresh is part of the same stage: drivers read the
    # restored fields from enrichment_v2.json, so a body that
    # re-attaches events without refreshing the packet leaves
    # the reader marking stale context.
    ("enrichment_refresh",
     ("ENRICHMENT REFRESH", "enrichment_v2.json",
      "restored_endpoint_context", "restored_decision_signal")),
    ("story_slim", ("slim_events.py", "events_story.json")),
    ("preflight_story", ("preflight-story",)),
    ("batch_split", ("BATCH SPLIT STEP", "main_split_batches.py")),
    ("merge_main", ("merge_main.py",)),
    ("arbiter_producer",
     ("ARBITER PRODUCER STEP", "arbiter_producer.py")),
    # The unavailable-reasons producer runs after re-attach and
    # immediately before the census, so the census reads reasons
    # derived from the re-attached events of this run, never a
    # stale or hand-written reasons file.
    ("endpoint_unavailable_reasons",
     ("ENDPOINT UNAVAILABLE-REASONS PRODUCER STEP",
      "endpoint_unavailable_reasons.py",
      "endpoint_unavailable_reasons.json")),
    # Census runs on the promoted finals, bound to the generation
    # from an independent record, before slips, report or booking.
    ("endpoint_census",
     ("ENDPOINT CENSUS STEP", "endpoint_census_caller.py",
      "--generation-id")),
    ("engine_selfcheck",
     ("ENGINE SELF-CHECK", "engine_selfcheck.py")),
    ("validation_gate", ("VALIDATION GATE", "validate_board.py")),
    ("suite_gate", ("suite_gate.py", "--suite-gate")),
    ("booking", ("book_slips_api.py", "--book")),
    ("telegram_delivery", ("Telegram",)),
    ("whatsapp_delivery", ("WhatsApp",)),
    ("feeling_lucky_guard", ("Feeling Lucky", "WhatsApp-only")),
)
REQUIRED_STEP_ORDER = ("ENDPOINT RE-ATTACH STEP",
                       "ENRICHMENT REFRESH", "BATCH SPLIT STEP",
                       "ARBITER PRODUCER STEP",
                       "ENDPOINT UNAVAILABLE-REASONS PRODUCER STEP",
                       "ENDPOINT CENSUS STEP",
                       "ENGINE SELF-CHECK", "VALIDATION GATE")


def missing_required_steps(name, body):
    """Required main-pipeline steps absent from body, by step name."""
    if not name.startswith(MAIN_PIPELINE_PREFIX) or body is None:
        return []
    return [step for step, markers in REQUIRED_MAIN_STEPS
            if any(marker not in body for marker in markers)]


def required_step_order_errors(name, body):
    if not name.startswith(MAIN_PIPELINE_PREFIX) or body is None:
        return []
    positions = [(marker, body.find(marker))
                 for marker in REQUIRED_STEP_ORDER]
    errors = []
    for (earlier, pos_a), (later, pos_b) in zip(positions,
                                                positions[1:]):
        if pos_a >= 0 and pos_b >= 0 and pos_a > pos_b:
            errors.append("%s after %s" % (earlier, later))
    return errors


# Real chat or device UUIDs in the repo main-pipeline file are
# contamination copied from a saved job. Placeholders such as
# <chat_id> and saved-chat are not identities and stay lawful.
_CHAT_ID_CONTAMINATION = re.compile(
    r"(?:chat_id|device_id)[\"']?\s*[:=]\s*[\"']?"
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def chat_id_contamination(name, text):
    """True when the repo main body carries a real chat/device UUID."""
    if not name.startswith(MAIN_PIPELINE_PREFIX) or text is None:
        return False
    return bool(_CHAT_ID_CONTAMINATION.search(text))


def _identity_mismatch(repo_fm, saved_fm):
    for field in ("name", "id"):
        repo_val, saved_val = _field(repo_fm, field), _field(
            saved_fm, field)
        if repo_val and saved_val and repo_val != saved_val:
            return field
    return None


def plan_sync(repo_crons, saved_crons, today=None):
    if today is None:
        today = datetime.datetime.now(
            ZoneInfo("Africa/Lagos")).date()
    entries = _allowlist(repo_crons)
    plan = []
    seen_saved = set()
    for section in SECTIONS:
        repo_dir = os.path.join(repo_crons, section)
        saved_dir = os.path.join(saved_crons, section)
        repo_names = (sorted(n for n in os.listdir(repo_dir)
                             if n.endswith(".md"))
                      if os.path.isdir(repo_dir) else [])
        saved_names = (sorted(n for n in os.listdir(saved_dir)
                              if n.endswith(".md"))
                       if os.path.isdir(saved_dir) else [])
        for name in repo_names:
            repo_path = os.path.join(repo_dir, name)
            saved_path = os.path.join(saved_dir, name)
            seen_saved.add((section, name))
            row = {"section": section, "name": name,
                   "repo_path": repo_path, "saved_path": saved_path}
            with open(repo_path, encoding="utf-8") as fh:
                repo_text = fh.read()
            repo_fm, repo_body = _split(repo_text)
            row["repo_chat_id_contamination"] = \
                chat_id_contamination(name, repo_text)
            if repo_body is not None:
                row["repo_body_sha256"] = _sha(repo_body)
                row["repo_enabled"] = _field(repo_fm, "enabled")
                row["repo_id"] = _field(repo_fm, "id")
                row["repo_schedule"] = _schedule_key(repo_fm)
                row["repo_duplicate_keys"] = _duplicate_keys(
                    repo_fm)
                row["repo_noncanonical_keys"] = \
                    _noncanonical_keys(repo_fm)
                row["missing_required_steps"] = missing_required_steps(
                    name, repo_body)
                row["required_step_order_errors"] = \
                    required_step_order_errors(name, repo_body)
            if repo_body is None:
                row["action"] = "refuse-unparseable-repo"
            elif row["repo_duplicate_keys"]:
                row["action"] = "refuse-duplicate-frontmatter-repo"
            elif row["repo_noncanonical_keys"]:
                row["action"] = \
                    "refuse-noncanonical-frontmatter-repo"
            elif row["repo_chat_id_contamination"]:
                # Delivery routing is preserved from the saved
                # frontmatter; a real chat or device UUID in the
                # repo file is copied saved state, never source.
                row["action"] = \
                    "refuse-chat-id-contamination-repo"
            elif not os.path.isfile(saved_path):
                row["action"] = (
                    "accepted-repo-only"
                    if _allowlist_accepts(
                        row, "repo-only", row.get("repo_enabled"),
                        entries, today, row.get("repo_id"),
                        row.get("repo_schedule"))
                    else "refuse-repo-only")
            else:
                with open(saved_path, encoding="utf-8") as fh:
                    saved_fm, saved_body = _split(fh.read())
                if saved_body is not None:
                    row["saved_body_sha256"] = _sha(saved_body)
                    row["saved_enabled"] = _field(saved_fm, "enabled")
                    row["saved_id"] = _field(saved_fm, "id")
                    row["saved_schedule"] = _schedule_key(saved_fm)
                    row["saved_duplicate_keys"] = _duplicate_keys(
                        saved_fm)
                    row["saved_noncanonical_keys"] = \
                        _noncanonical_keys(saved_fm)
                    row["saved_missing_required_steps"] = \
                        missing_required_steps(name, saved_body)
                if saved_body is None:
                    row["action"] = "refuse-unparseable-saved"
                elif row["saved_duplicate_keys"]:
                    row["action"] = \
                        "refuse-duplicate-frontmatter-saved"
                elif row["saved_noncanonical_keys"]:
                    row["action"] = \
                        "refuse-noncanonical-frontmatter-saved"
                elif _identity_mismatch(repo_fm, saved_fm):
                    row["action"] = "refuse-name-mismatch"
                    row["mismatch_field"] = _identity_mismatch(
                        repo_fm, saved_fm)
                elif row.get("repo_enabled") != row.get(
                        "saved_enabled"):
                    # Body sync preserves live frontmatter, so a
                    # differing enabled state would otherwise hide
                    # a live enabled job behind a disabled repo
                    # record, or the reverse. Refuse until the
                    # repo record matches the live state.
                    row["action"] = "refuse-enabled-mismatch"
                elif _schedule_key(repo_fm) != _schedule_key(saved_fm):
                    row["action"] = "refuse-schedule-mismatch"
                elif row["missing_required_steps"] or row[
                        "required_step_order_errors"]:
                    # A repo body missing a required step never
                    # syncs over the saved body, even when the
                    # saved body is missing it too: the repo is
                    # the reviewed source and must be fixed first.
                    row["action"] = "refuse-required-step-regression"
                elif repo_body == saved_body:
                    row["action"] = "in-sync"
                else:
                    row["action"] = "update"
                    row["new_text"] = saved_fm + repo_body
                    row["_saved_frontmatter"] = saved_fm
                    row["_repo_body"] = repo_body
            plan.append(row)
        for name in saved_names:
            if (section, name) in seen_saved:
                continue
            saved_path = os.path.join(saved_dir, name)
            row = {"section": section, "name": name,
                   "repo_path": os.path.join(repo_dir, name),
                   "saved_path": saved_path,
                   "action": "refuse-saved-only"}
            try:
                with open(saved_path, encoding="utf-8") as fh:
                    saved_fm, saved_body = _split(fh.read())
            except OSError:
                saved_fm, saved_body = None, None
            if saved_body is not None:
                row["saved_body_sha256"] = _sha(saved_body)
                row["saved_enabled"] = _field(saved_fm, "enabled")
                row["saved_id"] = _field(saved_fm, "id")
                row["saved_schedule"] = _schedule_key(saved_fm)
                row["saved_duplicate_keys"] = _duplicate_keys(
                    saved_fm)
                row["saved_noncanonical_keys"] = \
                    _noncanonical_keys(saved_fm)
                if not row["saved_duplicate_keys"] and \
                        not row["saved_noncanonical_keys"] and \
                        _allowlist_accepts(
                            row, "saved-only",
                            row.get("saved_enabled"), entries,
                            today, row.get("saved_id"),
                            row.get("saved_schedule")):
                    row["action"] = "accepted-saved-only"
            plan.append(row)
    return plan


def apply_sync(plan):
    """Write updates, then read each saved file back and prove it.

    Readback proof per row: saved frontmatter byte-identical to
    the pre-apply saved frontmatter (enabled state, schedule and
    delivery routing preserved), body hash equal to the repo body
    hash, and required steps still present. A failed readback
    raises instead of reporting a sync that did not land.
    """
    applied = []
    for row in plan:
        if row["action"] != "update":
            continue
        tmp = row["saved_path"] + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(row["new_text"])
        os.replace(tmp, row["saved_path"])
        with open(row["saved_path"], encoding="utf-8") as fh:
            readback_fm, readback_body = _split(fh.read())
        row["readback_frontmatter_preserved"] = (
            readback_fm == row.get("_saved_frontmatter"))
        row["readback_body_sha256"] = (
            _sha(readback_body) if readback_body is not None else None)
        row["readback_enabled"] = _field(readback_fm, "enabled")
        row["readback_schedule"] = _schedule_key(readback_fm)
        row["readback_missing_required_steps"] = \
            missing_required_steps(row["name"], readback_body)
        if not row["readback_frontmatter_preserved"] \
                or row["readback_body_sha256"] != row.get(
                    "repo_body_sha256") \
                or row["readback_enabled"] != row.get("saved_enabled") \
                or row["readback_schedule"] != row.get(
                    "saved_schedule") \
                or row["readback_missing_required_steps"]:
            raise RuntimeError(
                "saved cron readback failed for %s/%s: frontmatter "
                "preserved=%s body hash match=%s enabled %s->%s "
                "schedule match=%s missing steps=%s"
                % (row["section"], row["name"],
                   row["readback_frontmatter_preserved"],
                   row["readback_body_sha256"] == row.get(
                       "repo_body_sha256"),
                   row.get("saved_enabled"), row["readback_enabled"],
                   row["readback_schedule"] == row.get(
                       "saved_schedule"),
                   row["readback_missing_required_steps"]))
        applied.append(row["name"])
    return applied


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo-crons", default=DEFAULT_REPO)
    ap.add_argument("--saved-crons", default=DEFAULT_SAVED)
    ap.add_argument("--apply", action="store_true",
                    help="write updates (default: dry-run plan only)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    plan = plan_sync(args.repo_crons, args.saved_crons)
    applied = apply_sync(plan) if args.apply else []
    public = [{k: v for k, v in row.items()
               if k != "new_text" and not k.startswith("_")}
              for row in plan]
    if args.json:
        print(json.dumps({"applied": applied, "plan": public},
                         indent=1, sort_keys=True))
    else:
        for row in public:
            print("%-28s %s/%s" % (row["action"], row["section"],
                                   row["name"]))
        print("applied: %s" % (", ".join(applied) if applied
                               else "none (dry-run)" if not args.apply
                               else "none"))
    pending = [r for r in plan if r["action"] == "update"
               and r["name"] not in applied]
    refused = [r for r in plan if r["action"].startswith("refuse-")]
    return 2 if pending or refused else 0


if __name__ == "__main__":
    sys.exit(main())
