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
the S1 validated directive registry adapted to entries carrying
id, kind, date_wat, scope and, for Peter rows, exact_words. A
hand-made row set, a row with no kind, a duplicate identifier or
an unknown registry shape refuses instead of loading empty.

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
    r"|reject\w*)(?![A-Za-z])",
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
SLICE_CAP = re.compile(r"\[\s*:\s*\d+\s*\]|islice\([^)]*,\s*\d+\s*\)")
CONFIG_LIMIT = re.compile(
    r"(?:['\"](?:per_\w+|max\w*|min\w*|cap|limit|quota|ceiling|floor"
    r"|threshold|cutoff)['\"]|(?<![A-Za-z])(?:per_\w+|max_\w+|min_\w+"
    r"|cap|limit|quota|ceiling|floor|threshold|cutoff)(?![A-Za-z]))"
    r"\s*[:=]\s*\d")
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
    match = re.match(r"^(\d{4})-(\d{2})-(\d{2})(?:[ T].*)?$",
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
    if not _meaningful(entry.get("scope")):
        errors.append("scope %r is missing or not meaningful"
                      % (entry.get("scope"),))
    if kind in PETER_KINDS and not _meaningful(
            entry.get("exact_words")):
        errors.append("Peter entry without exact_words; a summary "
                      "never substitutes")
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


def load_registry(data, today=None):
    """Validated registry entries by id. Invalid shape refuses.

    The only accepted input is the S1 validated directive registry
    adapted to entries, or rows, carrying the contract fields.
    """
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
    depth = 0
    for pos in range(first, index):
        text = re.sub(r"""(['"])(?:(?!\1).)*\1""", "", lines[pos])
        depth += (text.count("(") + text.count("[") + text.count("{")
                  - text.count(")") - text.count("]")
                  - text.count("}"))
        if depth > 0 or lines[pos].rstrip().endswith(("\\", ",")):
            return True
    return False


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
    if SLICE_CAP.search(line) or CONFIG_LIMIT.search(line):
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


def _condition_rule(lines, index):
    """Block indexes when a condition plus enforcing body is a rule."""
    parts = _condition(lines[index])
    if not parts:
        return None
    indent, condition, body = parts
    if not (RULE_WORDS.search(condition)
            or NUMERIC_COMPARISON.search(condition)
            or SLICE_CAP.search(condition)
            or CONFIG_LIMIT.search(condition)):
        return None
    block = _block_indexes(lines, index, indent, body)
    text = body if block == [index] else "\n".join(
        lines[pos] for pos in block)
    if not BLOCK_ACTION.search(text):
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
        errors = _entry_errors(entry)
        if errors:
            blocks.append(("invalid_registry_row",
                           "registry row %s is invalid: %s"
                           % (rid, "; ".join(errors))))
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
        for position in chunk["removed_annotations"]:
            for pos in range(position, len(chunk["lines"])):
                if _is_code_line(chunk["lines"][pos]):
                    eligible.add(pos)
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
            if _parse_annotation(raw[1:]):
                chunk["removed_annotations"].append(
                    len(chunk["lines"]))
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
        if args.registry:
            try:
                registry = load_registry(_read_json(args.registry))
            except ValueError as exc:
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
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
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
