#!/usr/bin/env python3
"""Orphan rule audit: every enforced rule needs a named source.

Solution S4, 25 Dec 2026 WAT. Parallel lanes invented rules that no
directive gave: a league base rate fence, an audit label fencing
signed Arbiter finals, a maximum legs per league cap, a captcha stop
rule, a provisional funnel census gate. Each looked sensible in its
lane. None traced to Peter's words.

This audit scans a diff, or named code surfaces, for rule bearing
lines and statements: caps, filters, demotions, watchlist moves,
gates, fences, thresholds, exclusion reasons, slice caps, numeric
comparison fences, config numeric limits and condition blocks whose
body drops, returns, raises or collects. A rule bearing statement
passes only when an annotation binding that statement maps it to a
validated directive registry row that is a Peter directive or a
Peter decision carrying exact words, date and scope:

    # rule-map: D05 effect=finality
    # rule-map: D09 effect=rank lines=2

The annotation binds the next statement only, or the next named
number of code lines when lines=N is stated. Every identifier in
the list is judged. A named lane choice may explain ranking,
logging, printing or labelling only, with that closed effect
vocabulary. It never authorises an enforced rule. Provisional
rows, unknown identifiers, invalid registry rows and unmapped
lines block merge and print as a Peter decision packet: keep,
narrow, or remove, or map the rule to a registry row carrying
Peter's exact words.

A line that is not a rule at all may say so only with a checkable
reason of at least three words and a named reviewer acceptance:

    # rule-map: none-not-a-rule effect=log reviewer=lane256 reason=counts printed rows only

Warnings fail the merge gate by default. The registry input is
the S1 directive registry file itself, adapted here: only a
verbatim exact row becomes a Peter row, partial and unknown rows
block as verbatim_not_exact. Contract entries carrying id, kind,
date_wat, scope and, for Peter rows, exact_words are also accepted.
The gate pins the registry path and sha256 and refuses a mismatch.
A row with no kind, a duplicate identifier or an unknown registry
shape refuses instead of loading empty.

Decision log schema, validated by --decision-log: every entry has
id, kind, a real date_wat and a meaningful scope. Peter entries
carry exact_words. Lane choices and provisional entries carry
owner and a review date that has not passed, and must not claim
rule authority under any alias. superseded_by and supersedes must
name known entries, must be reciprocal and must not cycle.

Pre-merge caller mode generates the diff itself from merge base
to exact head and refuses when git cannot produce it:

    python3 orphan_rule_audit.py --registry registry.json \
        --base origin/main --head HEAD

Usage:
    python3 orphan_rule_audit.py --registry registry.json \
        [--diff change.diff] [--path files/slip_builder.py ...] \
        [--decision-log decisions.json] [--json]

Exit 0 no block and no warn, 1 block or warn found, 2 usage error.
"""
import argparse
import ast
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo

RULE_WORDS = re.compile(
    r"(?<![A-Za-z])(?:league_below_floor|below_floor|not_supported"
    r"|watchlist|demot\w*|fence|fences|gate|gates|cap|caps|capped"
    r"|ceiling|floor|threshold|thresholds|exclud\w*|maximum|minimum"
    r"|max_\w+|min_\w+|limit\w*|stop_rule|provisional|filter\w*"
    r"|quota|quotas|ban|banned|bans|disallow\w*|ineligible|cutoff"
    r"|cut_off|upper_bound|lower_bound|at_most|blacklist|veto"
    r"|reject\w*|halt\w*)(?![A-Za-z])",
    re.IGNORECASE)
ENFORCING = re.compile(
    r"(=|<=|>=|<|>|return|raise|assert|continue|break|append|add\(|discard"
    r"|remove\(|block|withhold|skip|reject|refuse|drop|empty|exit)",
    re.IGNORECASE)
STRING_LITERAL = re.compile(r"""(['"])(?:(?!\1).){2,}\1""")
ANNOTATION = re.compile(
    r"rule-map:\s*([A-Za-z0-9_,\- ]+?)(?:\s+effect=(\w+))?"
    r"(?:\s+lines=(\d+))?(?:\s+reviewer=([\w.\-]+))?"
    r"(?:\s+reason=(.+?))?\s*$")
SLICE_CAP = re.compile(
    r"\[\s*(?:-?\d+\s*:\s*-?\d*|-?\d*\s*:\s*-?\d+)\s*\]"
    r"|islice\(.+,\s*\d+\s*\)")
CONFIG_LIMIT = re.compile(
    r"(?:['\"](?:per[-_]?\w+|max[-_]?\w*|min[-_]?\w*|cap|limit|quota"
    r"|ceiling|floor|threshold|cutoff)['\"]"
    r"|(?<![A-Za-z])(?:per[-_]?\w+|max[-_]?\w+|min[-_]?\w+"
    r"|cap|limit|quota|ceiling|floor|threshold|cutoff)(?![A-Za-z]))"
    r"\s*[:=]\s*\d", re.IGNORECASE)
EXCLUSION_CALL = re.compile(
    r"\.(?:discard|remove)\s*\("
    r"|\b(?:ban|disallow|blacklist|veto|reject|exclude|drop)_\w+\s*\("
    r"|\b(?:ban|disallow)\s*\(", re.IGNORECASE)
ELIGIBILITY_NAME = re.compile(
    r"\b\w*(?:eligible|qualified|admitted|allowed)\w*\b",
    re.IGNORECASE)
EMPTYING_ASSIGN = re.compile(
    r"^\s*\w+\s*=\s*(?:\[\]|\{\}|set\(\)|dict\(\)|list\(\))\s*$")
LABEL_ASSIGN = re.compile(
    r"^\s*\w*label\w*\s*=\s*(['\"]).*\1\s*(?:#.*)?$",
    re.IGNORECASE)
ARITHMETIC_ASSIGN = re.compile(
    r"^\s*(\w+)\s*=\s*[\w.]+(?:\s*[-+*/]\s*[\w.]+)+\s*(?:#.*)?$")
MAX_ANNOTATION_LINES = 10
PETER_EFFECTS = {
    "cap", "ceiling", "floor", "fence", "gate", "filter",
    "exclusion", "exclude", "demotion", "demote", "watchlist",
    "threshold", "quota", "ban", "reject", "cutoff", "limit",
    "finality", "final", "selection", "select", "booking", "book",
    "delivery", "deliver", "halt", "buffer", "rank", "ranking",
    "log", "logging", "print", "printing", "label", "labelling",
    "labeling", "stop", "withhold", "provisional", "eligibility",
    "admission", "population", "category", "odds", "market",
    "directive", "decision", "rule", "send", "generate",
}
DECISION_LOG_KEYS = {
    "id", "kind", "date_wat", "date", "scope", "exact_words",
    "owner", "review_date", "superseded_by", "supersedes",
    "source", "note",
}
NUMERIC_COMPARISON = re.compile(
    r"(?:\d+(?:\.\d+)?\s*(?:<=|>=|<|>|==|!=)"
    r"|(?:<=|>=|<|>|==|!=)\s*\d+(?:\.\d+)?)")
BLOCK_ACTION = re.compile(
    r"\b(?:continue|break|return|raise|drop\w*|reject\w*|skip\w*"
    r"|exclud\w*|withhold\w*|discard|remove|append|add|pop|exit)\b"
    r"|SystemExit",
    re.IGNORECASE)
NONRULE_EFFECTS = {
    "rank", "ranking", "log", "logging", "print", "printing",
    "label", "labelling", "labeling",
}
PETER_KINDS = {"peter_directive", "peter_decision"}
KNOWN_KINDS = PETER_KINDS | {"lane_choice", "provisional"}
AUTHORITY_KEYS = {
    "authorises_rule", "authorizes_rule", "rule_authority",
    "authoritative_rule", "is_rule", "enforced_rule",
}


def _today_lagos():
    return datetime.now(ZoneInfo("Africa/Lagos")).date()


def _parse_date(value):
    # Strict: a date with any suffix, banana included, refuses.
    match = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})",
                         str(value or "").strip())
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)),
                    int(match.group(3)))
    except ValueError:
        return None


def _meaningful(value, minimum=3):
    text = str(value or "").strip()
    return (len(text) >= minimum and any(ch.isalpha() for ch in text)
            and text.lower() not in {"tbd", "none", "unknown"})


def _entry_errors(entry, today=None, require_review_future=False):
    """Shape errors for one registry or decision log entry."""
    today = today or _today_lagos()
    errors = []
    kind = entry.get("kind")
    if kind not in KNOWN_KINDS:
        errors.append("kind %r is not one of %s"
                      % (kind, sorted(KNOWN_KINDS)))
    parsed = _parse_date(entry.get("date_wat") or entry.get("date"))
    if parsed is None:
        errors.append("date_wat %r is not a real YYYY-MM-DD date"
                      % (entry.get("date_wat"),))
    elif parsed > today:
        errors.append("date_wat %s is in the future" % parsed)
    if not _meaningful(entry.get("scope"), minimum=6):
        errors.append("scope %r is missing or below the meaningful "
                      "floor; one word such as cap names no scope"
                      % (entry.get("scope"),))
    if kind in PETER_KINDS and not _meaningful(
            entry.get("exact_words"), minimum=12):
        errors.append("Peter entry without exact_words at the "
                      "meaningful floor; a summary or a word such "
                      "as yes never substitutes")
    if kind in ("lane_choice", "provisional"):
        for key, value in entry.items():
            lowered = str(key).lower()
            if value and (lowered in AUTHORITY_KEYS
                          or "authori" in lowered):
                errors.append(
                    "%s claims rule authority; lane choices and "
                    "provisional rows never become rules silently"
                    % lowered)
        if not _meaningful(entry.get("owner")):
            errors.append("missing owner")
        review = _parse_date(entry.get("review_date"))
        if review is None:
            errors.append("review_date %r is not a real YYYY-MM-DD "
                          "date" % (entry.get("review_date"),))
        elif require_review_future and review < today:
            errors.append("review_date %s has passed" % review)
    return errors


def _adapt_s1_registry(rows, today=None):
    """S1 directive registry rows to audit entries.

    Only a verbatim exact row becomes a Peter row carrying
    exact_peter_words, the structured date_iso and scope. Partial
    and unknown rows load as named non-authorising entries, so a
    rule mapped to one blocks as verbatim_not_exact instead of
    passing on a fragment or on recorded substance.
    """
    if not isinstance(rows, list) or not rows:
        raise ValueError("S1 registry rows must be a non-empty list")
    entries = {}
    for row in rows:
        if not isinstance(row, dict) or not str(
                row.get("id") or "").strip():
            raise ValueError("S1 registry row without id: %r" % (row,))
        rid = str(row["id"]).strip()
        if rid in entries:
            raise ValueError("%s: duplicate registry id" % rid)
        status = str(row.get("verbatim_status") or "").strip()
        if status not in ("exact", "partial", "unknown"):
            raise ValueError(
                "%s: verbatim_status %r is not exact, partial or "
                "unknown" % (rid, status))
        if status != "exact":
            entries[rid] = {"id": rid,
                            "kind": "verbatim_" + status,
                            "scope": row.get("scope") or ""}
            continue
        entry = {"id": rid, "kind": "peter_directive",
                 "date_wat": row.get("date_iso"),
                 "scope": row.get("scope"),
                 "exact_words": row.get("exact_peter_words")}
        errors = _entry_errors(entry, today=today)
        if errors:
            raise ValueError("%s: %s" % (rid, "; ".join(errors)))
        entries[rid] = entry
    return entries


def load_registry(data, today=None):
    """Validated registry entries by id. Invalid shape refuses.

    Accepted inputs are the S1 directive registry itself, adapted
    here with exact rows only authorising, or entries and rows
    already carrying the contract fields.
    """
    if isinstance(data, dict) and (
            str(data.get("schema") or "").startswith(
                "directive-registry")
            or (isinstance(data.get("rows"), list) and data["rows"]
                and isinstance(data["rows"][0], dict)
                and "verbatim_status" in data["rows"][0])):
        return _adapt_s1_registry(data.get("rows"), today=today)
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        present = [key for key in ("entries", "rows") if key in data]
        if len(present) != 1:
            raise ValueError(
                "registry must carry exactly one of entries or rows; "
                "unknown registry shape refuses")
        rows = data[present[0]]
    else:
        raise ValueError("registry must be a list or an object with "
                         "entries; unknown registry shape refuses")
    if not isinstance(rows, list) or not rows:
        raise ValueError("registry entries must be a non-empty list")
    entries = {}
    for row in rows:
        if not isinstance(row, dict) or not str(
                row.get("id") or "").strip():
            raise ValueError("registry row without id: %r" % (row,))
        rid = str(row["id"]).strip()
        if rid in entries:
            raise ValueError("%s: duplicate registry id" % rid)
        errors = _entry_errors(row, today=today)
        if errors:
            raise ValueError("%s: %s" % (rid, "; ".join(errors)))
        entries[rid] = dict(row, id=rid)
    return entries


def validate_decision_log(data, today=None):
    """Schema errors for a decision log. Empty list means valid."""
    today = today or _today_lagos()
    entries = data.get("entries") if isinstance(data, dict) else data
    if not isinstance(entries, list):
        return ["decision log must be a list or an object with entries"]
    if not entries:
        return ["decision log entries are empty; an empty log "
                "records no decision and validates nothing"]
    errors = []
    by_id = {}
    for entry in entries:
        if not isinstance(entry, dict) or not entry.get("id"):
            errors.append("entry without id: %r" % (entry,))
            continue
        if entry["id"] in by_id:
            errors.append("%s: duplicate id" % entry["id"])
            continue
        by_id[entry["id"]] = entry
    for entry in by_id.values():
        eid = entry["id"]
        for key in entry:
            if key not in DECISION_LOG_KEYS:
                errors.append(
                    "%s: unknown key %r refuses; the entry key set "
                    "is closed so authority aliases such as enforces "
                    "or rule_power cannot ride in" % (eid, key))
        for error in _entry_errors(
                entry, today=today, require_review_future=True):
            errors.append("%s: %s" % (eid, error))
        for field in ("superseded_by", "supersedes"):
            target = entry.get(field)
            if target:
                if target == eid:
                    errors.append("%s: %s names itself" % (eid, field))
                elif target not in by_id:
                    errors.append("%s: %s names unknown entry %r"
                                  % (eid, field, target))
        newer = entry.get("superseded_by")
        if newer in by_id and by_id[newer].get("supersedes") != eid:
            errors.append(
                "%s: superseded_by %s is not reciprocal; %s must "
                "name supersedes %s" % (eid, newer, newer, eid))
        older = entry.get("supersedes")
        if older in by_id and by_id[older].get("superseded_by") != eid:
            errors.append(
                "%s: supersedes %s is not reciprocal; %s must "
                "name superseded_by %s" % (eid, older, older, eid))
    for field in ("superseded_by", "supersedes"):
        for entry in by_id.values():
            seen, cur = set(), entry
            while cur.get(field):
                nxt = cur[field]
                if nxt in seen:
                    errors.append("%s: %s chain cycles at %s"
                                  % (entry["id"], field, nxt))
                    break
                seen.add(nxt)
                cur = by_id.get(nxt) or {}
    return errors


def _parse_annotation(line):
    match = ANNOTATION.search(line)
    if not match:
        return None
    ids = [part.strip() for part in match.group(1).split(",")
           if part.strip()]
    if not ids:
        return None
    return {"ids": ids, "effect": (match.group(2) or "").lower(),
            "lines": int(match.group(3)) if match.group(3) else 1,
            "reviewer": match.group(4), "reason": match.group(5),
            "start": match.start()}


def _is_code_line(line):
    stripped = line.strip()
    return bool(stripped) and not stripped.startswith("#")


def _is_continuation(lines, first, index):
    """True only while the bound statement is still open at index.

    A completed multiline filler closes its brackets before the
    target line, so depth is back to zero and binding breaks.
    """
    depth = 0
    for pos in range(first, index):
        text = re.sub(r"""(['"])(?:(?!\1).)*\1""", "", lines[pos])
        depth += (text.count("(") + text.count("[") + text.count("{")
                  - text.count(")") - text.count("]")
                  - text.count("}"))
    if depth > 0:
        return True
    return index > first and lines[index - 1].rstrip().endswith("\\")


def _annotation_for(lines, index):
    """Annotation binding this statement, never by mere distance."""
    own = _parse_annotation(lines[index])
    if own and lines[index][:own["start"]].strip().strip("#").strip():
        return own
    for back in range(index - 1, max(-1, index - 41), -1):
        if not lines[back].strip().startswith("#"):
            continue
        ann = _parse_annotation(lines[back])
        if not ann:
            continue
        code = [pos for pos in range(back + 1, index + 1)
                if _is_code_line(lines[pos])]
        if not code or code[-1] != index:
            continue
        if len(code) <= ann["lines"]:
            return ann
        if _is_continuation(lines, code[0], index):
            return ann
    return None


def _is_rule_line(line):
    stripped = line.strip()
    if stripped.startswith(("#", "import ", "from ")):
        return False
    if re.search(r"=\s*None\s*(#.*)?$", stripped):
        return False
    if re.match(r"(?:print|logging\.\w+|logger\.\w+|log\.\w+)\s*\(",
                stripped):
        return False
    if "rule-map:" in line and not RULE_WORDS.search(
            line.split("rule-map:")[0]):
        return False
    if LABEL_ASSIGN.match(line):
        # Naming a label enforces nothing. An exclusion reason in
        # an append or return still judges below.
        return False
    arithmetic = ARITHMETIC_ASSIGN.match(line)
    if arithmetic and not RULE_WORDS.search(arithmetic.group(1)):
        # total = cap + floor is maths on named values, not a cap.
        # A rule word on the left hand side still judges.
        return False
    if SLICE_CAP.search(line) or CONFIG_LIMIT.search(line):
        return True
    if EXCLUSION_CALL.search(line):
        return True
    if re.search(r"=\s*[^=].*(?:<=|>=|<|>)\s*\d"
                 r"|=\s*\d+(?:\.\d+)?\s*(?:<=|>=|<|>)", line):
        # Boolean assignment carrying a numeric comparison, such
        # as eligible = leg.odds <= 2.10, is a fence in one line.
        return True
    if re.search(r"\bif\b.+\belse\b", line) and (
            NUMERIC_COMPARISON.search(line)
            or RULE_WORDS.search(line)):
        return True
    if re.search(r"\bfor\b.+\bif\b", line) and (
            RULE_WORDS.search(line)
            or NUMERIC_COMPARISON.search(line)):
        return True
    if not RULE_WORDS.search(line):
        return False
    return bool(ENFORCING.search(line) or STRING_LITERAL.search(line))


def _condition(line):
    match = re.match(r"^(\s*)(?:if|elif|while)\s+(.+?):\s*(.*)$", line)
    if not match:
        return None
    return len(match.group(1)), match.group(2), match.group(3)


def _block_indexes(lines, index, indent, same_line_body):
    if same_line_body and not same_line_body.startswith("#"):
        return [index]
    block = []
    for pos in range(index + 1, len(lines)):
        stripped = lines[pos].strip()
        if not stripped or stripped.startswith("#"):
            continue
        if len(lines[pos]) - len(lines[pos].lstrip()) <= indent:
            break
        block.append(pos)
    return block


def _condition_span(lines, index):
    """Indent, joined condition, body and colon line for a condition.

    A condition may span lines inside brackets. The joined text is
    judged, so a numeric comparison on the second line cannot hide.
    """
    match = re.match(r"^(\s*)(?:if|elif|while)\s+(.*)$", lines[index])
    if not match:
        return None
    indent = len(match.group(1))
    parts = [match.group(2)]
    pos = index
    while pos < len(lines):
        text = " ".join(parts)
        depth = (text.count("(") + text.count("[") + text.count("{")
                 - text.count(")") - text.count("]")
                 - text.count("}"))
        colon = re.search(r":\s*(.*)$", parts[-1])
        if depth <= 0 and colon and not parts[-1].rstrip().endswith(
                ("<", ">", "=", "!", "+", "-", "*", "/", ",", "(")):
            condition = text[:text.rfind(":")]
            return indent, condition, colon.group(1), pos
        pos += 1
        if pos >= len(lines) or pos - index > 6:
            return None
        parts.append(lines[pos].strip())
    return None


def _condition_is_rule(condition):
    return bool(RULE_WORDS.search(condition)
                or NUMERIC_COMPARISON.search(condition)
                or SLICE_CAP.search(condition)
                or CONFIG_LIMIT.search(condition)
                or ELIGIBILITY_NAME.search(condition)
                or EXCLUSION_CALL.search(condition))


def _body_enforces(text):
    if BLOCK_ACTION.search(text):
        return True
    return any(EMPTYING_ASSIGN.match(line)
               for line in text.splitlines())


def _condition_rule(lines, index):
    """Block indexes when a condition plus enforcing body is a rule."""
    span = _condition_span(lines, index)
    if not span:
        return None
    indent, condition, body, colon_line = span
    if not _condition_is_rule(condition):
        return None
    if body and not body.startswith("#"):
        block = [colon_line]
        text = body
    else:
        block = _block_indexes(lines, colon_line, indent, "")
        text = "\n".join(lines[pos] for pos in block)
    if not _body_enforces(text):
        return None
    return block


def _judge(path, number, line, lines, index, registry):
    ann = _annotation_for(lines, index)
    ids = ann["ids"] if ann else None
    effect = ann["effect"] if ann else ""
    base = {"path": path, "line": number, "text": line.strip()[:200],
            "effect": effect or None, "mapped_to": ids or []}
    if ann is None:
        code = ("provisional_unmapped" if "provisional" in line.lower()
                else "unmapped_rule")
        return dict(base, verdict="block", code=code, message=(
            "rule bearing statement maps to no registry row; Peter "
            "decision needed: keep, narrow, or remove, or map it to "
            "a registry row carrying his exact words"))
    if not effect:
        return dict(base, verdict="block",
                    code="annotation_effect_missing",
                    message="rule-map annotation states no effect")
    if ann["lines"] > MAX_ANNOTATION_LINES:
        return dict(base, verdict="block",
                    code="annotation_span_too_large",
                    message="rule-map lines=%d exceeds the named "
                            "maximum span of %d code lines; map each "
                            "statement or split the annotation"
                            % (ann["lines"], MAX_ANNOTATION_LINES))
    unique_ids = list(dict.fromkeys(ids))
    if "none-not-a-rule" in unique_ids:
        if len(unique_ids) > 1:
            return dict(base, verdict="block",
                        code="invalid_annotation",
                        message="none-not-a-rule cannot mix with "
                                "registry identifiers")
        reason = (ann["reason"] or "").strip()
        if effect not in NONRULE_EFFECTS:
            return dict(base, verdict="block",
                        code="declared_not_a_rule_effect",
                        message="none-not-a-rule effect %r is not "
                                "ranking, logging, printing or "
                                "labelling" % effect)
        if len(reason.split()) < 3 or len(reason) < 12:
            return dict(base, verdict="block",
                        code="declared_not_a_rule_reason",
                        message="none-not-a-rule reason is not "
                                "checkable; state at least three "
                                "words a reviewer can verify")
        if not ann["reviewer"]:
            return dict(base, verdict="block",
                        code="declared_not_a_rule_pending_review",
                        message="none-not-a-rule declaration blocks "
                                "pending named reviewer acceptance: "
                                "%s" % reason)
        return dict(base, verdict="warn", code="declared_not_a_rule",
                    message="declared not a rule, reviewer %s: %s"
                            % (ann["reviewer"], reason))
    blocks, warns = [], []
    for rid in unique_ids:
        entry = registry.get(rid)
        if entry is None:
            blocks.append(("unknown_registry_id",
                           "maps to %s, which no registry row "
                           "defines" % rid))
            continue
        if str(entry.get("kind") or "").startswith("verbatim_"):
            blocks.append((
                "verbatim_not_exact",
                "maps to %s, whose S1 verbatim status is %s; only "
                "an exact row authorises a rule, a fragment or "
                "recorded substance never does"
                % (rid, entry["kind"].split("_", 1)[1])))
            continue
        errors = _entry_errors(entry)
        if errors:
            blocks.append(("invalid_registry_row",
                           "registry row %s is invalid: %s"
                           % (rid, "; ".join(errors))))
            continue
        if entry["kind"] in PETER_KINDS:
            if effect not in PETER_EFFECTS:
                blocks.append((
                    "annotation_effect_unknown",
                    "effect %r is outside the closed Peter effect "
                    "vocabulary; name the rule class the row "
                    "authorises" % effect))
                continue
            row_words = set(re.findall(
                r"[a-z]+", ("%s %s" % (entry.get("scope") or "",
                                       entry.get("exact_words")
                                       or "")).lower()))
            if effect not in row_words and not ann["reviewer"]:
                blocks.append((
                    "annotation_effect_irrelevant",
                    "effect %s is named in neither the scope nor "
                    "the exact words of %s; the row does not name "
                    "this rule class. Peter decision packet: keep, "
                    "narrow, or remove, or a named reviewer "
                    "acceptance on the annotation" % (effect, rid)))
                continue
        if entry["kind"] == "provisional":
            blocks.append(("provisional_rule",
                           "maps to %s, a provisional row; a "
                           "provisional value is not a Peter "
                           "approved gate" % rid))
        elif entry["kind"] == "lane_choice":
            if effect not in NONRULE_EFFECTS:
                blocks.append((
                    "lane_choice_enforced",
                    "lane choice %s cannot authorise an enforced "
                    "rule (effect %s); Peter decision needed"
                    % (rid, effect)))
            elif _parse_date(entry.get("review_date")) < _today_lagos():
                blocks.append((
                    "lane_choice_review_expired",
                    "lane choice %s review date %s has passed"
                    % (rid, entry.get("review_date"))))
            else:
                warns.append((
                    "lane_choice_nonrule",
                    "lane choice %s explains %s only, never a rule"
                    % (rid, effect)))
    if blocks:
        code, message = blocks[0]
        if len(blocks) > 1:
            message += "; also " + "; ".join(
                "%s: %s" % item for item in blocks[1:])
        return dict(base, verdict="block", code=code, message=message)
    if warns:
        code, message = warns[0]
        return dict(base, verdict="warn", code=code, message=message)
    return dict(base, verdict="pass", code="mapped_to_peter_row",
                message="mapped to %s" % ", ".join(unique_ids))


def _prose_indexes(path, lines):
    """Docstring lines in Python surfaces and triple quoted prose."""
    skip = set()
    if (path or "").endswith(".py"):
        try:
            tree = ast.parse("\n".join(lines))
        except SyntaxError:
            tree = None
        if tree is not None:
            for node in ast.walk(tree):
                if not isinstance(node, (ast.Module, ast.FunctionDef,
                                         ast.AsyncFunctionDef,
                                         ast.ClassDef)):
                    continue
                if not node.body:
                    continue
                first = node.body[0]
                if (isinstance(first, ast.Expr)
                        and isinstance(first.value, ast.Constant)
                        and isinstance(first.value.value, str)):
                    skip.update(range(first.lineno - 1,
                                      first.end_lineno))
    delimiter = None
    for index, line in enumerate(lines):
        stripped = line.strip()
        if delimiter:
            skip.add(index)
            if delimiter in stripped:
                delimiter = None
            continue
        for mark in ('"""', "'''"):
            if stripped.startswith(mark):
                skip.add(index)
                if stripped.count(mark) < 2:
                    delimiter = mark
                break
    return skip


def scan_lines(path, lines, registry, numbers=None, judge_indexes=None):
    findings = []
    skip = _prose_indexes(path, lines)
    covered = set()
    for index, line in enumerate(lines):
        if index in skip or index in covered:
            continue
        eligible = judge_indexes is None or index in judge_indexes
        block = _condition_rule(lines, index)
        if block is not None and eligible:
            number = numbers[index] if numbers else index + 1
            findings.append(_judge(path, number, line, lines, index,
                                   registry))
            covered.update(pos for pos in block if pos != index)
            continue
        if eligible and _is_rule_line(line):
            number = numbers[index] if numbers else index + 1
            findings.append(_judge(path, number, line, lines, index,
                                   registry))
    return findings


def scan_text(path, text, registry):
    return scan_lines(path, text.splitlines(), registry)


def _skip_path(path, include_tests=False):
    normalised = (path or "").replace("\\", "/").lstrip("./")
    if normalised == "files/orphan_rule_audit.py":
        return True
    if normalised.endswith((".md", ".rst", ".txt", ".adoc")):
        return True
    if include_tests:
        return False
    return normalised == "files/tests/test_orphan_rule_audit.py"


def scan_diff(diff_text, registry, include_tests=False):
    """Added rule statements, plus rules whose mapping was removed."""
    findings = []
    path = None
    chunk = None

    def flush():
        if not chunk or path is None or _skip_path(path, include_tests):
            return
        eligible = set(chunk["added"])
        for position, span in chunk["removed_annotations"]:
            # A removed mapping rejudges every code line it bound,
            # not only the first following line.
            taken = 0
            for pos in range(position, len(chunk["lines"])):
                if taken >= span:
                    break
                if _is_code_line(chunk["lines"][pos]):
                    eligible.add(pos)
                    taken += 1
        for pos in sorted(chunk["added"]):
            # An added enforcing body under an existing context
            # condition introduces the fence. Judge the enclosing
            # condition with its body, not the bare continue.
            line = chunk["lines"][pos]
            if not (_body_enforces(line) or _is_rule_line(line)):
                continue
            indent = len(line) - len(line.lstrip())
            for back in range(pos - 1, -1, -1):
                text = chunk["lines"][back]
                if not text.strip() or text.strip().startswith("#"):
                    continue
                back_indent = len(text) - len(text.lstrip())
                if back_indent >= indent:
                    continue
                span = _condition_span(chunk["lines"], back)
                if span and _condition_is_rule(span[1]):
                    eligible.add(back)
                break
        findings.extend(scan_lines(
            path, chunk["lines"], registry, chunk["numbers"],
            judge_indexes=eligible))

    for raw in diff_text.splitlines():
        if raw.startswith("diff --git "):
            flush()
            path, chunk = None, None
            continue
        if raw.startswith("+++ "):
            flush()
            path = raw[4:].strip()
            if path.startswith("b/"):
                path = path[2:]
            chunk = None
            continue
        if raw.startswith("@@"):
            flush()
            match = re.search(r"\+(\d+)", raw)
            chunk = {"lines": [], "numbers": [], "added": set(),
                     "removed_annotations": [],
                     "number": int(match.group(1)) if match else 0}
            continue
        if path is None or chunk is None or raw.startswith(
                ("---", "index ")):
            continue
        if raw.startswith("+"):
            chunk["added"].add(len(chunk["lines"]))
            chunk["lines"].append(raw[1:])
            chunk["numbers"].append(chunk["number"])
            chunk["number"] += 1
        elif raw.startswith("-"):
            removed = _parse_annotation(raw[1:])
            if removed:
                chunk["removed_annotations"].append(
                    (len(chunk["lines"]), removed["lines"]))
        else:
            chunk["lines"].append(raw[1:] if raw.startswith(" ")
                                   else raw)
            chunk["numbers"].append(chunk["number"])
            chunk["number"] += 1
    flush()
    return findings


def audit(registry, diff_text=None, paths=(), include_tests=False):
    findings = []
    if diff_text is not None:
        findings.extend(scan_diff(diff_text, registry, include_tests))
    for path in paths:
        if _skip_path(path, include_tests):
            continue
        with open(path, encoding="utf-8", errors="replace") as handle:
            findings.extend(scan_text(path, handle.read(), registry))
    blocks = [f for f in findings if f["verdict"] == "block"]
    warns = [f for f in findings if f["verdict"] == "warn"]
    verdict = "block" if blocks else "warn" if warns else "pass"
    return {"verdict": verdict, "blocks": blocks, "warns": warns,
            "passes": [f for f in findings if f["verdict"] == "pass"],
            "judged": len(findings),
            "empty_diff": diff_text is not None
            and not diff_text.strip()}


def render_packet(result):
    lines = ["Orphan rule audit: %s, %d block, %d warn, %d mapped pass"
             % (result["verdict"], len(result["blocks"]),
                len(result["warns"]), len(result["passes"]))]
    if result.get("empty_diff"):
        lines.append("Empty diff: no change judged. This is not "
                     "pass proof for a branch with commits.")
    for finding in result["blocks"] + result["warns"]:
        lines.append("%s %s:%d [%s] %s" % (
            finding["verdict"].upper(), finding["path"],
            finding["line"], finding["code"], finding["message"]))
        lines.append("    %s" % finding["text"])
    if result["blocks"] or result["warns"]:
        lines.append(
            "Merge blocked. Each block or warn needs a Peter "
            "decision (keep, narrow, or remove) recorded with exact "
            "words, date and scope, removal of the rule, or named "
            "reviewer acceptance where the declaration shape allows "
            "it. A lane choice cannot clear a block.")
    return "\n".join(lines)


class _UsageError(Exception):
    pass


def _read_text(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError as exc:
        raise _UsageError("cannot read %s: %s" % (path, exc))


def _read_json(path):
    try:
        return json.loads(_read_text(path))
    except json.JSONDecodeError as exc:
        raise _UsageError("malformed json in %s: %s" % (path, exc))


def _git_diff(base, head):
    """Diff from merge base to exact head, refusing on any failure."""
    merge_base = subprocess.run(
        ["git", "merge-base", base, head],
        capture_output=True, text=True)
    if merge_base.returncode != 0 or not merge_base.stdout.strip():
        raise _UsageError(
            "cannot produce diff: git merge-base %s %s failed: %s"
            % (base, head, merge_base.stderr.strip()))
    diff = subprocess.run(
        ["git", "diff", "--no-ext-diff",
         merge_base.stdout.strip(), head, "--", "."],
        capture_output=True, text=True)
    if diff.returncode != 0:
        raise _UsageError(
            "cannot produce diff from merge base to %s: %s"
            % (head, diff.stderr.strip()))
    return diff.stdout


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry")
    parser.add_argument("--registry-sha256",
                        help="pinned sha256 of the registry file; "
                             "the gate line records the hash it "
                             "judged against and refuses a mismatch")
    parser.add_argument("--diff")
    parser.add_argument("--base")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--path", action="append", default=[])
    parser.add_argument("--decision-log")
    parser.add_argument("--include-tests", action="store_true")
    parser.add_argument("--fail-on-warn", action="store_true",
                        help="accepted for compatibility; warns fail "
                             "by default")
    parser.add_argument("--allow-warn", action="store_true",
                        help="census reporting only; the merge caller "
                             "must never pass this")
    parser.add_argument("--allow-empty-diff", action="store_true",
                        help="accept an empty diff as no change "
                             "judged; the merge caller must refuse "
                             "an empty diff for a branch with commits")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        if not args.diff and not args.path and not args.base \
                and not args.decision_log:
            raise _UsageError(
                "give --diff, --base, --path, or --decision-log")
        if (args.diff or args.path or args.base) and not args.registry:
            raise _UsageError(
                "--registry is required for diff, base and path "
                "modes; the S1 validated registry is the only input")
        registry = {}
        registry_record = None
        if args.registry:
            raw = _read_text(args.registry)
            digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
            if args.registry_sha256 and (
                    args.registry_sha256.strip().lower() != digest):
                raise _UsageError(
                    "registry %s sha256 %s does not match the "
                    "pinned hash %s; refusing to judge against an "
                    "unpinned registry"
                    % (args.registry, digest, args.registry_sha256))
            registry_record = {"path": args.registry,
                               "sha256": digest}
            try:
                registry = load_registry(json.loads(raw))
            except (ValueError, json.JSONDecodeError) as exc:
                raise _UsageError("invalid registry %s: %s"
                                  % (args.registry, exc))
        errors = []
        if args.decision_log:
            errors = validate_decision_log(
                _read_json(args.decision_log))
        diff_text = None
        if args.base:
            diff_text = _git_diff(args.base, args.head)
        elif args.diff:
            diff_text = _read_text(args.diff)
        try:
            result = audit(registry, diff_text, args.path,
                           args.include_tests)
        except OSError as exc:
            raise _UsageError("cannot read scan path: %s" % exc)
    except _UsageError as exc:
        print("BLOCK usage: %s" % exc)
        return 2
    result["decision_log_errors"] = errors
    result["registry"] = registry_record
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        if registry_record:
            print("Registry: %s sha256=%s"
                  % (registry_record["path"],
                     registry_record["sha256"]))
        print(render_packet(result))
        for error in errors:
            print("BLOCK decision-log: %s" % error)
    if result.get("empty_diff") and not args.allow_empty_diff:
        return 2
    if result["blocks"] or errors:
        return 1
    if result["warns"] and not args.allow_warn:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
