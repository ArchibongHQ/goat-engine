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
date_wat, scope and, for Peter rows, exact_words are also accepted,
under a closed key set, so authority aliases such as enforces or
rule_power refuse by name. Diff, base and path gate modes require
the registry sha256 pin and refuse a mismatch or a missing pin, so
a fabricated registry row cannot stand in unpinned. An unpinned
run is possible only as --census, printed CENSUS ONLY, and is not
a gate verdict. A row with no kind, a duplicate identifier or an
unknown registry shape refuses instead of loading empty.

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
        --registry-sha256 <pinned hash> \
        [--diff change.diff] [--path files/slip_builder.py ...] \
        [--decision-log decisions.json] [--json]
    python3 orphan_rule_audit.py --registry registry.json --census \
        --path files/slip_builder.py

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
import textwrap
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
_BOUND_EXPR = (r"(?:-?\d+|[\w.]+)"
               r"(?:\s*[-+*/]\s*(?:-?\d+|[\w.]+))+")
SLICE_CAP = re.compile(
    r"\[\s*(?:-?\d+\s*:\s*-?\d*|-?\d*\s*:\s*-?\d+)\s*\]"
    r"|\[\s*(?:" + _BOUND_EXPR + r"\s*:[^\]]*"
    r"|[^:\]]*:\s*" + _BOUND_EXPR + r")\s*\]"
    r"|islice\(.+,\s*(?:\d+\s*[-+*/]\s*\d+|\d+)\s*\)")
# Count in name selection helpers. The count must end the name or
# carry a selection noun, so top2_legs and take_3_legs judge
# while lawful top2_report, first2chars and take2_minutes, where
# the digit names a report, a width or a wait, do not.
_COUNT_WORD = (r"(?:one|two|three|four|five|six|seven|eight|nine"
               r"|ten|eleven|twelve|thirteen|fourteen|fifteen"
               r"|sixteen|seventeen|eighteen|nineteen"
               r"|(?:twenty|thirty|forty|fifty|sixty|seventy"
               r"|eighty|ninety)(?:one|two|three|four|five|six"
               r"|seven|eight|nine)?|hundred|dozen|\d+)")
_COUNT_NOUN = (r"(?:legs|leg|picks|pick|bets|bet|selections"
               r"|selection|fixtures|fixture|matches|match|teams"
               r"|team|entries|entry|rows|row|items|item"
               r"|candidates|candidate)")
_COUNT_SUFFIX = r"(?:_?" + _COUNT_NOUN + r")?\s*\("
_SELECT_VERB = (r"(?:first|take|choose|best|pick|select|keep|top"
                r"|head|grab|shortlist)")
HELPER_CAP = re.compile(
    r"\b\w*(?:trim|truncate|cap|limit)_(?:(?:to|at)_)?"
    + _COUNT_WORD + _COUNT_SUFFIX
    + r"|\bkeep_" + _COUNT_WORD + _COUNT_SUFFIX
    + r"|\b" + _SELECT_VERB + r"(?:_(?:top|best))?_"
    + _COUNT_WORD + _COUNT_SUFFIX
    + r"|\b" + _SELECT_VERB + r"\d+" + _COUNT_SUFFIX
    + r"|\b" + _SELECT_VERB + r"_" + _COUNT_NOUN + r"_?\d+\s*\("
    + r"|\b(?:keep_best|keep_top|select_best|best_of|top_n|head"
    r"|first_n|take_first|trim|truncate|limit_to|cap_at|keep|take"
    r"|first|limit|cap)\w*\s*\(.*\,\s*\d+\s*\)",
    re.IGNORECASE)
# Camel case count helpers judge like the snake forms:
# trimEleven and grabLegs2 block, while trimElevenReports and
# grabLegs2Report, where the count names a report, do not. The
# count word or digit must end the name or carry a selection
# noun before the call, exactly as in the snake pattern.
_COUNT_WORD_CAP = (
    r"(?:One|Two|Three|Four|Five|Six|Seven|Eight|Nine|Ten"
    r"|Eleven|Twelve|Thirteen|Fourteen|Fifteen|Sixteen"
    r"|Seventeen|Eighteen|Nineteen"
    r"|(?:Twenty|Thirty|Forty|Fifty|Sixty|Seventy|Eighty"
    r"|Ninety)(?:One|Two|Three|Four|Five|Six|Seven|Eight"
    r"|Nine)?|Hundred|Dozen)")
_COUNT_NOUN_CAP = (
    r"(?:Legs|Leg|Picks|Pick|Bets|Bet|Selections|Selection"
    r"|Fixtures|Fixture|Matches|Match|Teams|Team|Entries"
    r"|Entry|Rows|Row|Items|Item|Candidates|Candidate)")
CAMEL_HELPER_CAP = re.compile(
    r"\b(?:trim|truncate|cap|limit|keep|first|take|choose|best"
    r"|pick|select|top|head|grab|shortlist)"
    r"(?:Top|Best)?"
    r"(?:" + _COUNT_WORD_CAP + r"(?:" + _COUNT_NOUN_CAP + r")?"
    r"|" + _COUNT_NOUN_CAP + r"\d+"
    r"|\d+(?:" + _COUNT_NOUN_CAP + r")?)\s*\(")
REMOVAL_ASSIGN = re.compile(
    r"^\s*\w+\s*=\s*(?:without|exclude|drop|remove|reject"
    r"|filter_out|prune|strip_out)\w*\s*\(", re.IGNORECASE)
FILTER_ASSIGN = re.compile(
    r"^\s*\w+\s*=\s*(?:(?:list|tuple|set)\s*\()?\s*"
    r"(?:\[.+\bfor\b.+\bif\b"
    r"|[^=]*\bfor\b.+\bif\b.+\))"
    r"|^\s*\w+\s*=\s*(?:list\s*\(\s*)?filter\s*\("
    r"|^\s*[\w.]+\[\s*:\s*\]\s*=\s*"
    r"(?:(?:list|tuple|set)\s*\()?\s*"
    r"(?:\[.+\bfor\b.+\bif\b|[^=]*\bfor\b.+\bif\b.+\))"
    r"|^\s*[\w.]+\[\s*:\s*\]\s*=\s*"
    r"(?:list\s*\(\s*)?filter\s*\(")
DELETE_STMT = re.compile(
    r"^\s*del\s+\w+(?:\s*\[[^\]]+\]|\s*\.\w+)?\s*(?:#.*)?$")
_FLAG_NAMES = (r"(?:bookable|eligible|allowed|admitted|qualified"
               r"|excluded|dropped|watchlist|demoted|banned|blocked"
               r"|ineligible)")
# A flag write judges at any literal value, truthy or falsy:
# eligible set to 1 or yes fences exactly as eligible set to
# False, because writing the flag inside a rule condition is
# the fence shape. The syntax tree judge below is the primary
# reader; these line patterns are the fragment fallback.
_FLAG_VALUE = (r"(?:True|False|None"
               r"|[-+]?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?"
               r"|'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\""
               r"|\[[^\]]*\]|\{[^}]*\}|\([^)]*\))")
_FLAG_END = r"(?![\w.])"
_UPDATE_KWARGS = (r"(?:\w+\s*=\s*[^,()]+,\s*)*" + _FLAG_NAMES
                  + r"\s*=\s*" + _FLAG_VALUE + _FLAG_END)
_UPDATE_DICT = (r"\{"
                r"(?:\s*['\"][\w-]+['\"]\s*:\s*"
                r"(?:\[[^\]]*\]|\{[^}]*\}|\([^)]*\)|[^,{}]+),\s*)*"
                r"\s*['\"]" + _FLAG_NAMES
                + r"['\"]\s*:\s*" + _FLAG_VALUE + _FLAG_END)
_UPDATE_PAIRS = (r"[\[(]\s*"
                 r"(?:\(\s*['\"][\w-]+['\"]\s*,\s*"
                 r"(?:\[[^\]]*\]|\{[^}]*\}|\([^)]*\)|[^,()]+)"
                 r"\)\s*,\s*)*"
                 r"\(\s*['\"]" + _FLAG_NAMES
                 + r"['\"]\s*,\s*" + _FLAG_VALUE + _FLAG_END)
FLAG_ASSIGN = re.compile(
    r"^\s*[\w.]+\." + _FLAG_NAMES + r"\s*=\s*" + _FLAG_VALUE
    + _FLAG_END
    + r"|^\s*\w+\[\s*['\"]" + _FLAG_NAMES
    + r"['\"]\s*\]\s*=\s*" + _FLAG_VALUE + _FLAG_END
    + r"|^\s*setattr\s*\(\s*[\w.]+\s*,\s*['\"]" + _FLAG_NAMES
    + r"['\"]\s*,\s*" + _FLAG_VALUE + _FLAG_END
    + r"|^\s*[\w.]+\.update\s*\(\s*" + _UPDATE_KWARGS
    # A flag key anywhere in the update judges, not only first,
    # and in every ordinary spelling: a dict literal, a star
    # dict, a dict() call with keywords, a dict literal or a
    # pair sequence, or a bare pair sequence. Key order and
    # spelling are ordinary code, so label first and eligible
    # second is the same fence as eligible first.
    + r"|^\s*[\w.]+\.update\s*\(\s*(?:\*\*\s*)?" + _UPDATE_DICT
    + r"|^\s*[\w.]+\.update\s*\(\s*(?:\*\*\s*)?dict\s*\(\s*(?:"
    + _UPDATE_KWARGS + r"|" + _UPDATE_DICT + r"|" + _UPDATE_PAIRS
    + r")"
    + r"|^\s*[\w.]+\.update\s*\(\s*" + _UPDATE_PAIRS)
SET_DIFF_ASSIGN = re.compile(r"^\s*(\w+)\s*=\s*\1\s*-\s*[\{\[]")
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
    "finality", "final", "booking", "book",
    "delivery", "deliver", "halt", "buffer", "rank", "ranking",
    "log", "logging", "print", "printing", "label", "labelling",
    "labeling", "stop", "withhold", "provisional", "eligibility",
    "admission", "send", "generate",
}
# Generic words such as market, odds, rule, directive, decision,
# category, population, selection and select are absent: a
# shared generic word between effect and scope is not relevance.
GENERIC_REVIEWERS = {
    "anyone", "everyone", "somebody", "anybody", "all", "team",
    "reviewer", "unknown", "tbd", "none", "lane", "agent",
    "peter", "coordinator",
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


_CONFIG_SEGMENTS = {
    "cap", "caps", "limit", "limits", "quota", "quotas", "ceiling",
    "floor", "threshold", "thresholds", "cutoff", "max", "maximum",
    "min", "minimum",
}
_CONFIG_UNITS = {
    "league", "team", "fixture", "match", "day", "slip",
    "category", "market", "bookmaker", "competition",
}


_FLAG_NAME_SET = {
    "bookable", "eligible", "allowed", "admitted", "qualified",
    "excluded", "dropped", "watchlist", "demoted", "banned",
    "blocked", "ineligible",
}


def _flag_literal(node):
    """Literal value of either truthiness in a flag write.

    Eligible set to 1, yes or a one item list judges beside
    eligible set to False, 0 or None: writing the eligibility
    flag at all inside a rule condition is the fence shape, so
    the literal spelling does not decide it. A computed or
    variable value judges in the computed judge below,
    folded where constant, unjudged where runtime.
    """
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, (ast.List, ast.Tuple, ast.Set, ast.Dict)):
        return True
    if isinstance(node, ast.UnaryOp) and isinstance(
            node.op, (ast.USub, ast.UAdd, ast.Not, ast.Invert)):
        return _flag_literal(node.operand)
    if isinstance(node, ast.Call) and isinstance(
            node.func, ast.Name) and node.func.id in (
            "set", "list", "dict", "tuple"):
        return not node.args and not node.keywords
    return False


def _mapping_flag(node):
    """Literal flag entry in a mapping or pair sequence node."""
    if isinstance(node, ast.Dict):
        for key, value in zip(node.keys, node.values):
            if key is None:
                if _mapping_flag(value):
                    return True
            elif (isinstance(key, ast.Constant)
                    and key.value in _FLAG_NAME_SET
                    and _flag_literal(value)):
                return True
        return False
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        for elt in node.elts:
            if (isinstance(elt, (ast.List, ast.Tuple))
                    and len(elt.elts) == 2
                    and isinstance(elt.elts[0], ast.Constant)
                    and elt.elts[0].value in _FLAG_NAME_SET
                    and _flag_literal(elt.elts[1])):
                return True
        return False
    if isinstance(node, ast.Call) and isinstance(
            node.func, ast.Name) and node.func.id == "dict":
        for keyword in node.keywords:
            if keyword.arg is None:
                if _mapping_flag(keyword.value):
                    return True
            elif (keyword.arg in _FLAG_NAME_SET
                    and _flag_literal(keyword.value)):
                return True
        return any(_mapping_flag(arg) for arg in node.args)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return _mapping_flag(node.left) or _mapping_flag(node.right)
    return False


def _call_flag(node):
    """Flag write by update, setdefault or setattr call."""
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Name) and func.id == "setattr":
        return (len(node.args) >= 3
                and isinstance(node.args[1], ast.Constant)
                and node.args[1].value in _FLAG_NAME_SET
                and _flag_literal(node.args[2]))
    if not isinstance(func, ast.Attribute):
        return False
    if func.attr == "update":
        for keyword in node.keywords:
            if keyword.arg is None:
                if _mapping_flag(keyword.value):
                    return True
            elif (keyword.arg in _FLAG_NAME_SET
                    and _flag_literal(keyword.value)):
                return True
        return any(_mapping_flag(arg) for arg in node.args)
    if func.attr == "setdefault":
        return (bool(node.args)
                and isinstance(node.args[0], ast.Constant)
                and node.args[0].value in _FLAG_NAME_SET
                and (len(node.args) == 1
                     or _flag_literal(node.args[1])))
    return False


def _merge_flag_value(value):
    """Merged dict value carrying a literal flag entry.

    A plain dict literal holding eligible is data and does not
    judge. A union, an unpacking dict literal or dict(leg,
    eligible=1) builds the merged dict; it judges when the
    assignment target is a hinted rule container, including
    one slot of a tuple assignment, and stays plain data
    under an unhinted name until it flows into a flag write.
    """
    if isinstance(value, ast.BinOp) and isinstance(
            value.op, ast.BitOr):
        return _mapping_flag(value)
    if isinstance(value, ast.Dict) and any(
            key is None for key in value.keys):
        return _mapping_flag(value)
    if (isinstance(value, ast.Call)
            and isinstance(value.func, ast.Name)
            and value.func.id == "dict" and value.args):
        return any(keyword.arg in _FLAG_NAME_SET
                   and _flag_literal(keyword.value)
                   for keyword in value.keywords)
    return False


def _target_flag_write(target, value):
    """Flag target paired with its assigned value.

    Tuple and list targets unpack beside their values, nested
    pairs included, so leg.eligible, leg.label equals False, x
    judges the flag slot and leaves the label slot lawful. A
    starred target takes the middle values, so only the fixed
    slots before and after it pair up. A variable value
    judges in the computed judge below.
    """
    if _merge_flag_value(value) and _segment_hint(
            target, _CONTAINER_SEGMENTS):
        return True
    if (isinstance(target, ast.Attribute)
            and target.attr in _FLAG_NAME_SET
            and _flag_literal(value)):
        return True
    if (isinstance(target, ast.Subscript)
            and isinstance(target.slice, ast.Constant)
            and target.slice.value in _FLAG_NAME_SET
            and _flag_literal(value)):
        return True
    if isinstance(target, (ast.Tuple, ast.List)) and isinstance(
            value, (ast.Tuple, ast.List)):
        targets, values = list(target.elts), list(value.elts)
        # A starred literal sequence on the value side expands
        # in place: False, *['x', True] pairs three slots.
        pos = 0
        while pos < len(values):
            elt = values[pos]
            if (isinstance(elt, ast.Starred) and isinstance(
                    elt.value, (ast.Tuple, ast.List))):
                values[pos:pos + 1] = elt.value.elts
            else:
                pos += 1
        starred = [pos for pos, elt in enumerate(targets)
                   if isinstance(elt, ast.Starred)]
        spread = [pos for pos, elt in enumerate(values)
                  if isinstance(elt, ast.Starred)]
        if not starred and not spread:
            return (len(targets) == len(values) and any(
                _target_flag_write(elt, val)
                for elt, val in zip(targets, values)))
        if len(starred) == 1 and not spread:
            head = starred[0]
            tail = len(targets) - head - 1
            if len(values) < head + tail:
                return False
            pairs = list(zip(targets[:head], values[:head]))
            if tail:
                pairs += list(zip(targets[-tail:], values[-tail:]))
            return any(_target_flag_write(elt, val)
                       for elt, val in pairs)
        if len(spread) == 1 and not starred:
            head = spread[0]
            tail = len(values) - head - 1
            if len(targets) < head + tail:
                return False
            pairs = list(zip(targets[:head], values[:head]))
            if tail:
                pairs += list(zip(targets[-tail:], values[-tail:]))
            return any(_target_flag_write(elt, val)
                       for elt, val in pairs)
    return False


def _assign_flag(node):
    """Flag write by assignment, merge assignment or union."""
    if isinstance(node, ast.AugAssign):
        # leg.eligible and-equals False and the subscript form
        # write the flag in place, exactly as plain assignment.
        if _target_flag_write(node.target, node.value):
            return True
        return (isinstance(node.op, ast.BitOr)
                and _mapping_flag(node.value)
                and _segment_hint(node.target,
                                  _CONTAINER_SEGMENTS))
    if isinstance(node, ast.AnnAssign):
        targets, value = [node.target], node.value
    elif isinstance(node, ast.Assign):
        targets, value = node.targets, node.value
    else:
        return False
    if value is None:
        return False
    return any(_target_flag_write(target, value)
               for target in targets)


def _structural_flag_write(text):
    """Flag write judged on the logical statement, by syntax tree.

    The line patterns judge one physical line and one simple
    argument shape, so a multiline body, a comma inside an
    earlier label value, a label built by a call, a dict or
    pair sequence beside an eligible keyword, an unpacked dict
    beside the flag key, list pairs and empty falsy values all
    passed. Parsing the statement judges the arguments as
    written, in every ordinary spelling, while a label or seen
    write stays lawful. A fragment that does not parse falls
    back to the line patterns in the caller.
    """
    if not any(name in text for name in _FLAG_NAME_SET):
        return False
    try:
        tree = ast.parse(textwrap.dedent(text))
    except (SyntaxError, ValueError):
        return False
    for node in ast.walk(tree):
        if _call_flag(node) or _assign_flag(node):
            return True
    return False


# Computed flag writes: constant folding, fail-closed unknowns.
#
# Lane740 coordinator repair of the lane723 named detector
# limit. A dynamic key built from literal parts, a zip of
# literal pairs, a variable bound to a literal, an earlier
# mapping, an aliased update method, a helper returning a
# literal patch and a computed setattr name all judge exactly
# as the literal spelling judges. A shape that cannot be
# judged, a runtime key, value, mapping or method in a flag
# write position, blocks as unjudged_computed_rule instead of
# passing clean. A rule-map annotation binding the statement
# still judges through the registry, so a mapped computed
# shape passes.
#
# Rule container identification, stated plainly: a flag write
# position is an attribute or subscript target whose name or
# key folds to the closed flag name set, an update, setdefault
# or setattr call carrying a flag entry, a merge or union
# building a mapping with a flag entry into an assignment, or
# any of those shapes feeding such a position through a
# variable, zip, alias or helper. Unknown shapes judge
# unjudged only in a flag write position, or on a receiver
# whose dotted name carries a rule container hint segment
# below. A counts dict carrying an eligible count key
# is data, not a rule container, so no environment
# shape hints a receiver.
# Ordinary zip, setattr, alias and helper use outside those
# positions stays clean, and plain dict data holding a flag
# key stays clean until it flows into a flag write position.
# Lane754 closes the lane748 fail-open spellings inside those
# families: a subscript key built by concatenation or a call,
# a runtime write through vars of a hinted receiver, a tracked
# mapping mutated at runtime before it flows, and a renamed
# container alias carrying the hint until reassigned. Lane763
# closes the lane760 spellings in the same families: a walrus
# rename binds the hint like a plain assignment, a tracked
# flag mapping assigned into a hinted target judges its
# tracked state, and a runtime write through getattr dict
# unwraps exactly as vars unwraps. Lane787 closes the two
# lane777 lows: a walrus bound in a subscript target key, a
# del subscript, or an annotation binds like a value-side
# walrus, and a copy or deepcopy producer into a hinted
# target judges its source mapping like dict of that source.
# Cross-file helpers, reflection beyond a folded getattr
# name, branch-sensitive dataflow and loop-carried shapes
# stay human review: statements walk in source order, both
# branches in turn, last assignment wins.
_CONTAINER_SEGMENTS = {
    "leg", "legs", "row", "rows", "pick", "picks", "selection",
    "selections", "fixture", "fixtures", "candidate",
    "candidates", "entry", "entries", "bet", "bets", "slip",
    "slips", "team", "teams", "match", "matches", "final",
    "finals",
}
_MUTATING_METHODS = {"update", "setdefault"}
_HELPER_DEPTH_CAP = 4
_MERGE_SEGMENTS = {
    "merge", "patch", "update", "apply", "leg", "legs", "row",
    "rows", "pick", "selection", "entry", "dict", "mapping",
    "flag", "flags",
}


def _pure_merge_name(name):
    """Merge verb name with no other meaning segments.

    merge_patch and apply_patch judge as merge calls.
    apply_overlap_cap and apply_slip_contract carry their own
    rule meaning in the name and judge through the ordinary
    rule word and condition paths, never as a merge of a
    mapping argument they may not even take.
    """
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name or "")
    segments = [part.lower() for part in spaced.split("_") if part]
    return bool(segments) and set(segments) <= _MERGE_SEGMENTS \
        and bool({"merge", "patch", "update", "apply"}
                 .intersection(segments))
_UNJUDGED = "unjudged_computed_rule"


def _unwrap_receiver(node):
    """Judge the object behind a receiver spelling.

    vars(obj) and getattr(obj, '__dict__') write the object
    dict, and a walrus receiver (thing := leg) is the bound
    value, so each unwraps to the object it writes. A folded
    getattr name unwraps in the judge methods, where folding
    is available; the literal name unwraps here.
    """
    while True:
        if isinstance(node, ast.NamedExpr):
            node = node.value
            continue
        if isinstance(node, ast.Call) and isinstance(
                node.func, ast.Name) and not node.keywords:
            if node.func.id == "vars" and len(node.args) == 1:
                node = node.args[0]
                continue
            if node.func.id == "getattr" and len(node.args) == 2 \
                    and isinstance(node.args[1], ast.Constant) \
                    and node.args[1].value == "__dict__":
                node = node.args[0]
                continue
        return node


def _dotted(node):
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    node = _unwrap_receiver(node)
    if isinstance(node, ast.Subscript):
        return _dotted(node.value)
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return ""


def _root_name(node):
    node = _unwrap_receiver(node)
    while isinstance(node, (ast.Attribute, ast.Subscript)):
        node = _unwrap_receiver(node.value)
    return node.id if isinstance(node, ast.Name) else ""


_SINGULAR_SEGMENTS = _CONTAINER_SEGMENTS - {
    "legs", "rows", "picks", "selections", "fixtures",
    "candidates", "entries", "bets", "slips", "teams",
    "matches", "finals"}


def _segment_hint(node, segments_wanted):
    dotted = _dotted(node)
    if not dotted:
        return False
    segments = []
    for part in dotted.split("."):
        spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", part)
        segments.extend(s.lower() for s in spaced.split("_") if s)
    return bool(segments_wanted.intersection(segments))


def _alias_hint(node, env, position):
    root = _root_name(node)
    entry = (env or {}).get(root) if root else None
    return bool(entry and entry[0] == "container"
                and entry[1][position])


def _container_hint(node, env):
    return _alias_hint(node, env, 0) or _segment_hint(
        node, _CONTAINER_SEGMENTS)


def _singular_hint(node, env):
    return _alias_hint(node, env, 1) or _segment_hint(
        node, _SINGULAR_SEGMENTS)


def _map_state(entries=None, unknown_keys=False, unknown_parts=()):
    return {"entries": dict(entries or {}),
            "unknown_keys": bool(unknown_keys),
            "unknown_parts": list(unknown_parts)}


def _merge_states(states):
    out = _map_state()
    for state in states:
        if state is None:
            out["unknown_parts"].append("")
            continue
        out["entries"].update(state["entries"])
        out["unknown_keys"] = (out["unknown_keys"]
                               or state["unknown_keys"])
        out["unknown_parts"].extend(state["unknown_parts"])
    return out


def _state_verdict(state, base_names=(), allow_unjudged=True):
    flag_values = [value for key, value in state["entries"].items()
                   if key in _FLAG_NAME_SET]
    if "literal" in flag_values:
        return "unmapped_rule"
    if not allow_unjudged:
        return None
    if flag_values or state["unknown_keys"]:
        return _UNJUDGED
    if any(part not in base_names
           for part in state["unknown_parts"]):
        return _UNJUDGED
    return None


def _copy_env(env):
    """Scope copy with tracked mapping states copied too.

    A mutation inside a function or class body must not rewrite
    the tracked state the outer scope judges later flows by.
    """
    out = {}
    for name, entry in env.items():
        if entry and entry[0] == "mapping":
            state = entry[1]
            out[name] = ("mapping", _map_state(
                state["entries"], state["unknown_keys"],
                state["unknown_parts"]))
        else:
            out[name] = entry
    return out


_COPY_ALIAS_KINDS = ("copy_module", "copy_function", "copy_both")


def _copy_aliases(env):
    """Copy import alias entries currently bound in env."""
    return {name: entry[0] for name, entry in env.items()
            if entry and entry[0] in _COPY_ALIAS_KINDS}


def _merge_copy_aliases(env, *branches):
    """Keep a copy alias any branch may leave bound.

    Branch bodies walk one env in sequence, so a try import
    followed by an except fallback assignment, or a
    conditional clear of a module alias, would otherwise
    read as cleared on every path. The alias survives when
    any branch end still binds it, and one name bound as
    module in one branch and function in another merges to
    copy_both. When every branch clears it, nothing is
    restored and the sequential cleared entry stands.
    """
    merged = {}
    for branch in branches:
        for name, kind in branch.items():
            if name in merged and merged[name] != kind:
                merged[name] = "copy_both"
            else:
                merged[name] = kind
    for name, kind in merged.items():
        env[name] = (kind, None)


def _pattern_captures(pattern):
    """Names a match pattern binds: captures, star, and rest.

    Class, mapping, sequence, and or-patterns nest captures;
    a bare capture and an as-pattern bind their name. The
    wildcard binds nothing. Captured values are unknown to
    the judge, never tracked mappings.
    """
    names = []
    for node in ast.walk(pattern):
        kind = type(node).__name__
        if kind in ("MatchAs", "MatchStar") and node.name:
            names.append(node.name)
        elif kind == "MatchMapping" and node.rest:
            names.append(node.rest)
    return names


def _pattern_wildcard(pattern):
    """True when a pattern matches every subject value.

    The wildcard and a bare capture match anything; an
    or-pattern with a wildcard alternative does too. A
    guarded case never covers every path, so the caller
    checks the guard separately.
    """
    kind = type(pattern).__name__
    if kind == "MatchAs":
        return pattern.pattern is None
    if kind == "MatchOr":
        return any(_pattern_wildcard(part)
                   for part in pattern.patterns)
    return False


class _ComputedJudge:
    """Fold computed flag writes; block what cannot be judged."""

    def __init__(self, tree):
        self.tree = tree
        self.findings = {}
        self.helpers = {}
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef,
                                 ast.AsyncFunctionDef)):
                self.helpers[node.name] = node

    def note(self, node, code):
        if code is None:
            return
        index = node.lineno - 1
        if self.findings.get(index) != "unmapped_rule":
            self.findings[index] = code

    def run(self):
        self.walk_body(self.tree.body, {})
        return self.findings

    # -- constant folding -------------------------------------
    def fold(self, node, env, depth=0):
        if isinstance(node, ast.NamedExpr):
            return self.fold(node.value, env, depth)
        if isinstance(node, ast.Constant):
            if isinstance(node.value,
                          (str, int, float, bool, bytes)) \
                    or node.value is None:
                return True, node.value
            return False, None
        if isinstance(node, ast.Name):
            entry = env.get(node.id)
            if entry and entry[0] == "const":
                return True, entry[1]
            return False, None
        if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
            values = []
            for elt in node.elts:
                known, value = self.fold(elt, env, depth)
                if not known:
                    return False, None
                values.append(value)
            if isinstance(node, ast.Tuple):
                return True, tuple(values)
            if isinstance(node, ast.Set):
                try:
                    return True, set(values)
                except TypeError:
                    return False, None
            return True, values
        if isinstance(node, ast.Dict):
            out = {}
            for key, value in zip(node.keys, node.values):
                if key is None:
                    return False, None
                known_key, key_value = self.fold(key, env, depth)
                known_val, val_value = self.fold(value, env, depth)
                if not (known_key and known_val):
                    return False, None
                try:
                    out[key_value] = val_value
                except TypeError:
                    return False, None
            return True, out
        if isinstance(node, ast.UnaryOp):
            known, value = self.fold(node.operand, env, depth)
            if not known:
                return False, None
            try:
                if isinstance(node.op, ast.USub):
                    return True, -value
                if isinstance(node.op, ast.UAdd):
                    return True, +value
                if isinstance(node.op, ast.Not):
                    return True, not value
                if isinstance(node.op, ast.Invert):
                    return True, ~value
            except TypeError:
                return False, None
            return False, None
        if isinstance(node, ast.BinOp) and isinstance(
                node.op, (ast.Add, ast.Mult, ast.Mod)):
            known_left, left = self.fold(node.left, env, depth)
            known_right, right = self.fold(node.right, env, depth)
            if not (known_left and known_right):
                return False, None
            try:
                if isinstance(node.op, ast.Add):
                    value = left + right
                elif isinstance(node.op, ast.Mult):
                    value = left * right
                else:
                    value = left % right
            except (TypeError, ValueError, KeyError):
                return False, None
            if isinstance(value, str) and len(value) > 1000:
                return False, None
            return True, value
        if isinstance(node, ast.JoinedStr):
            parts = []
            for part in node.values:
                if isinstance(part, ast.Constant):
                    parts.append(str(part.value))
                    continue
                if isinstance(part, ast.FormattedValue) \
                        and part.format_spec is None:
                    known, value = self.fold(part.value, env, depth)
                    if not known:
                        return False, None
                    parts.append(str(value))
                    continue
                return False, None
            return True, "".join(parts)
        if isinstance(node, ast.IfExp):
            known, test = self.fold(node.test, env, depth)
            if known:
                return self.fold(node.body if test else node.orelse,
                                 env, depth)
            known_body, body = self.fold(node.body, env, depth)
            known_else, other = self.fold(node.orelse, env, depth)
            if known_body and known_else and body == other:
                return True, body
            return False, None
        if isinstance(node, ast.BoolOp):
            values = [self.fold(value, env, depth)
                      for value in node.values]
            if not all(known for known, _ in values):
                return False, None
            result = values[0][1]
            for _, value in values[1:]:
                if isinstance(node.op, ast.And):
                    result = result and value
                else:
                    result = result or value
            return True, result
        if isinstance(node, ast.Subscript):
            known_box, box = self.fold(node.value, env, depth)
            known_key, key = self.fold(node.slice, env, depth)
            if known_box and known_key:
                try:
                    return True, box[key]
                except (TypeError, KeyError, IndexError):
                    return False, None
            return False, None
        if isinstance(node, ast.Starred):
            return self.fold(node.value, env, depth)
        if isinstance(node, ast.Call):
            return self.fold_call(node, env, depth)
        return False, None

    def fold_call(self, node, env, depth):
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr == "format":
            known, template = self.fold(func.value, env, depth)
            if not known or not isinstance(template, str):
                return False, None
            args = [self.fold(arg, env, depth) for arg in node.args]
            kwargs = {kw.arg: self.fold(kw.value, env, depth)
                      for kw in node.keywords if kw.arg}
            if not all(known for known, _ in args) or not all(
                    known for known, _ in kwargs.values()):
                return False, None
            try:
                return True, template.format(
                    *[value for _, value in args],
                    **{key: value for key, (_, value)
                       in kwargs.items()})
            except (IndexError, KeyError, ValueError):
                return False, None
        if isinstance(func, ast.Attribute) and func.attr == "join":
            known, sep = self.fold(func.value, env, depth)
            if known and isinstance(sep, str) and len(node.args) == 1:
                known_items, items = self.fold(
                    node.args[0], env, depth)
                if known_items and all(
                        isinstance(item, str) for item in items):
                    return True, sep.join(items)
            return False, None
        if isinstance(func, ast.Name) and func.id == "str" \
                and len(node.args) == 1 and not node.keywords:
            known, value = self.fold(node.args[0], env, depth)
            if known and isinstance(value, (str, int, float, bool)):
                return True, str(value)
            return False, None
        if isinstance(func, ast.Name) and func.id in self.helpers:
            return self.helper_fold(node, env, depth)
        return False, None

    def helper_returns(self, fn):
        returns = []
        stack = list(fn.body)
        while stack:
            node = stack.pop()
            if isinstance(node, (ast.FunctionDef,
                                 ast.AsyncFunctionDef, ast.ClassDef,
                                 ast.Lambda)):
                continue
            if isinstance(node, ast.Return):
                returns.append(node)
                continue
            stack.extend(ast.iter_child_nodes(node))
        return returns

    def helper_env(self, node, fn, env, depth):
        bound = _copy_env(env)
        params = [arg.arg for arg in fn.args.posonlyargs]
        params += [arg.arg for arg in fn.args.args]
        for name, arg in zip(params, node.args):
            bound[name] = self.classify(arg, env, depth)
        for name in params[len(node.args):]:
            bound[name] = ("unknown", None)
        if fn.args.vararg:
            bound[fn.args.vararg.arg] = ("unknown", None)
        keyword_args = {kw.arg: kw.value for kw in node.keywords
                        if kw.arg}
        for arg in fn.args.kwonlyargs:
            if arg.arg in keyword_args:
                bound[arg.arg] = self.classify(
                    keyword_args[arg.arg], env, depth)
            else:
                bound[arg.arg] = ("unknown", None)
        if fn.args.kwarg:
            bound[fn.args.kwarg.arg] = ("unknown", None)
        return bound

    def helper_fold(self, node, env, depth):
        if depth >= _HELPER_DEPTH_CAP:
            return False, None
        fn = self.helpers[node.func.id]
        bound = self.helper_env(node, fn, env, depth)
        values = []
        for ret in self.helper_returns(fn):
            if ret.value is None:
                values.append((True, None))
            else:
                values.append(self.fold(ret.value, bound, depth + 1))
        if values and all(known for known, _ in values) and len(
                {repr(value) for _, value in values}) == 1:
            return True, values[0][1]
        return False, None

    def value_state(self, node, env, depth=0):
        if node is None:
            return "unjudged"
        known, _ = self.fold(node, env, depth)
        if known:
            return "literal"
        if isinstance(node, (ast.List, ast.Tuple, ast.Set,
                             ast.Dict)):
            return "literal"
        if isinstance(node, ast.Call) and isinstance(
                node.func, ast.Name) and node.func.id in (
                "set", "list", "dict", "tuple") \
                and not node.args and not node.keywords:
            return "literal"
        if isinstance(node, ast.Name):
            entry = env.get(node.id)
            if entry and entry[0] == "mapping" and not (
                    entry[1]["unknown_keys"]
                    or entry[1]["unknown_parts"]):
                return "literal"
        return "unjudged"

    # -- mapping shapes ---------------------------------------
    def seq_nodes(self, node, env, depth=0):
        if isinstance(node, (ast.List, ast.Tuple)):
            return list(node.elts)
        if isinstance(node, ast.Call) and isinstance(
                node.func, ast.Name) and node.func.id in (
                "list", "tuple") and len(node.args) == 1:
            return self.seq_nodes(node.args[0], env, depth)
        if isinstance(node, ast.BinOp) and isinstance(
                node.op, ast.Add):
            left = self.seq_nodes(node.left, env, depth)
            right = self.seq_nodes(node.right, env, depth)
            if left is not None and right is not None:
                return left + right
            return None
        known, value = self.fold(node, env, depth)
        if known and isinstance(value, (list, tuple)):
            return [ast.Constant(value=item) for item in value]
        return None

    def pair_entries(self, pairs, env, depth):
        entries = {}
        unknown_keys = False
        for pair in pairs:
            if not (isinstance(pair, (ast.List, ast.Tuple))
                    and len(pair.elts) == 2):
                unknown_keys = True
                continue
            known, key = self.fold(pair.elts[0], env, depth)
            if known and isinstance(key, str):
                entries[key] = self.value_state(
                    pair.elts[1], env, depth)
            elif known:
                entries[repr(key)] = "other"
            else:
                unknown_keys = True
        return _map_state(entries, unknown_keys)

    @staticmethod
    def _copy_source(node, env=None):
        """Source mapping of a copy producer call, or None.

        patch.copy() with no arguments, deepcopy(patch) in
        either spelling, and the standard library copy
        function as copy(patch), copy.copy(patch), or
        dict.copy(patch) produce the source mapping itself,
        so they judge exactly as dict(patch) judges. The
        same functions under an import alias judge through
        the env entry the import bound: copy_module for
        import copy as c, copy_function for from copy
        import copy as cp or deepcopy as dc, copy_both when
        branches bind one name both ways. A rebound alias
        carries no such entry, so shadowed spellings stay
        clean. A copy call carrying extra arguments or
        keywords, and a one-argument copy call on any other
        receiver, is not a copy spelling and stays an
        unknown producer.
        """
        if not isinstance(node, ast.Call) or node.keywords:
            return None
        func = node.func
        if isinstance(func, ast.Attribute) \
                and func.attr == "copy" and not node.args:
            return func.value
        if len(node.args) != 1:
            return None
        env = env or {}
        if isinstance(func, ast.Name) and (
                func.id in ("copy", "deepcopy")
                or (env.get(func.id) or (None,))[0] in (
                    "copy_function", "copy_both")):
            return node.args[0]
        if isinstance(func, ast.Attribute) and (
                func.attr == "deepcopy"
                or (func.attr == "copy"
                    and isinstance(func.value, ast.Name)
                    and (func.value.id in ("copy", "dict")
                         or (env.get(func.value.id)
                             or (None,))[0] in (
                                 "copy_module", "copy_both")))):
            return node.args[0]
        return None

    def eval_mapping(self, node, env, depth=0):
        if isinstance(node, ast.NamedExpr):
            return self.eval_mapping(node.value, env, depth)
        if isinstance(node, ast.Dict):
            entries = {}
            states = []
            unknown_keys = False
            for key, value in zip(node.keys, node.values):
                if key is None:
                    states.append(self.eval_mapping(value, env, depth))
                    continue
                known, key_value = self.fold(key, env, depth)
                if known and isinstance(key_value, str):
                    entries[key_value] = self.value_state(
                        value, env, depth)
                elif known:
                    entries[repr(key_value)] = "other"
                else:
                    unknown_keys = True
            states.append(_map_state(entries, unknown_keys))
            return _merge_states(states)
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            return self.pair_entries(list(node.elts), env, depth)
        if isinstance(node, ast.BinOp) and isinstance(
                node.op, ast.BitOr):
            return _merge_states([
                self.eval_mapping(node.left, env, depth),
                self.eval_mapping(node.right, env, depth)])
        if isinstance(node, ast.IfExp):
            return _merge_states([
                self.eval_mapping(node.body, env, depth),
                self.eval_mapping(node.orelse, env, depth)])
        if isinstance(node, ast.Starred):
            return self.eval_mapping(node.value, env, depth)
        if isinstance(node, ast.Name):
            entry = env.get(node.id)
            if entry and entry[0] == "mapping":
                state = entry[1]
                return _map_state(state["entries"],
                                  state["unknown_keys"],
                                  state["unknown_parts"])
            if entry and entry[0] == "const" \
                    and isinstance(entry[1], dict):
                return _map_state(
                    {str(key): "literal"
                     for key in entry[1]})
            return _map_state(unknown_parts=[node.id])
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id == "dict":
                states = [self.eval_mapping(arg, env, depth)
                          for arg in node.args]
                entries = {}
                for keyword in node.keywords:
                    if keyword.arg is None:
                        states.append(self.eval_mapping(
                            keyword.value, env, depth))
                    else:
                        entries[keyword.arg] = self.value_state(
                            keyword.value, env, depth)
                states.append(_map_state(entries))
                return _merge_states(states)
            if isinstance(func, ast.Name) and func.id == "zip":
                return self.eval_zip(node, env, depth)
            if isinstance(func, ast.Name) and func.id in (
                    "list", "tuple") and len(node.args) == 1:
                return self.eval_mapping(node.args[0], env, depth)
            if isinstance(func, ast.Name) \
                    and func.id in self.helpers:
                return self.helper_state(node, env, depth)
            source = self._copy_source(node, env)
            if source is not None:
                return self.eval_mapping(source, env, depth)
            return _map_state(unknown_parts=[""])
        return _map_state(unknown_parts=[""])

    def eval_zip(self, node, env, depth):
        if len(node.args) != 2:
            return _map_state(unknown_keys=True)
        keys = self.seq_nodes(node.args[0], env, depth)
        values = self.seq_nodes(node.args[1], env, depth)
        if keys is None:
            return _map_state(unknown_keys=True)
        entries = {}
        unknown_keys = False
        for pos, key_node in enumerate(keys):
            known, key = self.fold(key_node, env, depth)
            if not (known and isinstance(key, str)):
                if known:
                    entries[repr(key)] = "other"
                else:
                    unknown_keys = True
                continue
            if values is not None and pos < len(values):
                entries[key] = self.value_state(
                    values[pos], env, depth)
            else:
                entries[key] = "unjudged"
        return _map_state(entries, unknown_keys)

    def helper_state(self, node, env, depth):
        if depth >= _HELPER_DEPTH_CAP:
            return _map_state(unknown_parts=[""])
        fn = self.helpers[node.func.id]
        bound = self.helper_env(node, fn, env, depth)
        returns = self.helper_returns(fn)
        if not returns:
            return _map_state()
        return _merge_states([
            self.eval_mapping(ret.value, bound, depth + 1)
            if ret.value is not None else _map_state()
            for ret in returns])

    def classify(self, node, env, depth=0):
        if isinstance(node, ast.NamedExpr):
            return self.classify(node.value, env, depth)
        known, value = self.fold(node, env, depth)
        if known and not isinstance(value, dict):
            return ("const", value)
        if isinstance(node, ast.Attribute) \
                and node.attr in _MUTATING_METHODS:
            return ("alias", (_container_hint(node.value, env),
                              node.attr, _dotted(node.value)))
        if isinstance(node, ast.Name):
            entry = env.get(node.id)
            if entry:
                return entry
            if node.id == "setattr":
                return ("builtin_setattr", None)
            if _container_hint(node, env):
                return ("container", (True,
                                      _singular_hint(node, env)))
            return ("unknown", None)
        if _unwrap_receiver(node) is not node or isinstance(
                node, (ast.Attribute, ast.Subscript)):
            if _container_hint(node, env):
                return ("container", (True,
                                      _singular_hint(node, env)))
        if isinstance(node, ast.Call) and isinstance(
                node.func, ast.Name) and node.func.id == "getattr" \
                and len(node.args) >= 2:
            known_name, name = self.fold(node.args[1], env, depth)
            if known_name and name == "__dict__":
                if _container_hint(node.args[0], env):
                    return ("container", (True, _singular_hint(
                        node.args[0], env)))
                return ("unknown", None)
            method = name if known_name and name in \
                _MUTATING_METHODS else None
            if known_name and name not in _MUTATING_METHODS:
                return ("unknown", None)
            return ("alias", (_container_hint(node.args[0], env),
                              method, _dotted(node.args[0])))
        if isinstance(node, (ast.Dict, ast.List, ast.Tuple,
                             ast.Set)) or (
                isinstance(node, ast.BinOp)
                and isinstance(node.op, ast.BitOr)) or (
                isinstance(node, ast.Call) and (
                    (isinstance(node.func, ast.Name) and (
                        node.func.id in ("dict", "zip", "list",
                                         "tuple")
                        or node.func.id in self.helpers))
                    or self._copy_source(node, env) is not None)):
            return ("mapping", self.eval_mapping(node, env, depth))
        if known and isinstance(value, dict):
            return ("mapping", _map_state(
                {str(key): "literal" for key in value}))
        return ("unknown", None)

    # -- call judging -----------------------------------------
    def _call_mapping_state(self, args, keywords, env, depth):
        args = [arg for arg in args
                if not self._set_shaped(arg)]
        states = [self.eval_mapping(arg, env, depth)
                  for arg in args]
        entries = {}
        for keyword in keywords:
            if keyword.arg is None:
                states.append(self.eval_mapping(
                    keyword.value, env, depth))
            else:
                entries[keyword.arg] = self.value_state(
                    keyword.value, env, depth)
        states.append(_map_state(entries))
        return _merge_states(states)

    def _mutate_tracked(self, receiver, method, node, env,
                        depth=0):
        """Merge a mutating call into tracked mapping state.

        patch.update(extra) or a runtime setdefault key makes
        the earlier tracked state stale; the merged unknown
        parts and keys make a later flow into a leg block
        unjudged. A known label mutation merges clean. State
        mutates in place so a mapping alias shares it.
        """
        receiver = _unwrap_receiver(receiver)
        if not isinstance(receiver, ast.Name):
            return
        entry = env.get(receiver.id)
        if not entry or entry[0] != "mapping":
            return
        state = entry[1]
        if method == "update":
            merged = self._call_mapping_state(
                node.args, node.keywords, env, depth)
            state["entries"].update(merged["entries"])
            state["unknown_keys"] = (state["unknown_keys"]
                                     or merged["unknown_keys"])
            state["unknown_parts"].extend(
                merged["unknown_parts"])
        elif method == "setdefault" and node.args:
            known, key = self.fold(node.args[0], env, depth)
            if known and isinstance(key, str):
                value = node.args[1] if len(node.args) > 1 \
                    else None
                state["entries"][key] = self.value_state(
                    value, env, depth) if value is not None \
                    else "literal"
            elif known:
                state["entries"][repr(key)] = "other"
            else:
                state["unknown_keys"] = True
        elif method is None and node.args:
            state["unknown_keys"] = True

    def judge_update(self, node, args, keywords, env, hint,
                     receiver_base, depth=0):
        state = self._call_mapping_state(args, keywords, env,
                                         depth)
        flag_present = any(key in _FLAG_NAME_SET
                           for key in state["entries"])
        self.note(node, _state_verdict(
            state, base_names={receiver_base},
            allow_unjudged=hint or flag_present))

    @staticmethod
    def _set_shaped(node):
        if isinstance(node, (ast.GeneratorExp, ast.SetComp,
                             ast.Set)):
            return True
        if isinstance(node, (ast.List, ast.Tuple)):
            return bool(node.elts) and not any(
                isinstance(elt, (ast.List, ast.Tuple))
                and len(elt.elts) == 2 for elt in node.elts)
        return False

    def judge_setdefault(self, node, args, env, hint, depth=0):
        if not args:
            return
        known, key = self.fold(args[0], env, depth)
        if known and key in _FLAG_NAME_SET:
            value = args[1] if len(args) > 1 else None
            state = self.value_state(value, env, depth) \
                if value is not None else "literal"
            self.note(node, "unmapped_rule"
                      if state == "literal" else _UNJUDGED)
        elif not known and hint:
            self.note(node, _UNJUDGED)

    def judge_call(self, node, env, depth=0):
        func = node.func
        setattr_shape = (
            isinstance(func, ast.Name) and (
                func.id == "setattr"
                or (env.get(func.id) or (None,))[0]
                == "builtin_setattr")) or (
            isinstance(func, ast.Attribute)
            and func.attr == "__setattr__")
        if setattr_shape and len(node.args) >= 3:
            known, name = self.fold(node.args[1], env, depth)
            if known and name in _FLAG_NAME_SET:
                state = self.value_state(node.args[2], env, depth)
                self.note(node, "unmapped_rule"
                          if state == "literal" else _UNJUDGED)
            elif not known and _container_hint(node.args[0], env):
                self.note(node, _UNJUDGED)
            return
        if isinstance(func, ast.Attribute) \
                and func.attr in _MUTATING_METHODS:
            receiver = _unwrap_receiver(func.value)
            if isinstance(receiver, ast.Call) and isinstance(
                    receiver.func, ast.Name) \
                    and receiver.func.id == "getattr" \
                    and len(receiver.args) >= 2:
                # A folded dict name unwraps like vars; a
                # runtime name on a hinted receiver could be
                # the dict, so it surfaces unjudged. A known
                # other attribute is ordinary data.
                known_name, attr_name = self.fold(
                    receiver.args[1], env, depth)
                if known_name and attr_name == "__dict__":
                    receiver = _unwrap_receiver(receiver.args[0])
                elif known_name:
                    return
                elif _container_hint(receiver.args[0], env) \
                        and (node.args or node.keywords):
                    self.note(node, _UNJUDGED)
                    return
                else:
                    # The runtime name could be the dict of a
                    # tracked mapping, so its state goes stale
                    # exactly as a runtime method call makes it.
                    self._mutate_tracked(
                        receiver.args[0], None, node, env, depth)
                    return
            hint = _container_hint(receiver, env)
            base = _dotted(receiver).split(".")[0]
            if func.attr == "update":
                self.judge_update(node, node.args, node.keywords,
                                  env, hint, base, depth)
            else:
                self.judge_setdefault(node, node.args, env, hint,
                                      depth)
            self._mutate_tracked(receiver, func.attr, node, env,
                                 depth)
            return
        if isinstance(func, ast.Call) and isinstance(
                func.func, ast.Name) and func.func.id == "getattr" \
                and len(func.args) >= 2:
            known, method = self.fold(func.args[1], env, depth)
            hint = _container_hint(func.args[0], env)
            base = _dotted(func.args[0]).split(".")[0]
            if known and method == "update":
                self.judge_update(node, node.args, node.keywords,
                                  env, hint, base, depth)
            elif known and method == "setdefault":
                self.judge_setdefault(node, node.args, env, hint,
                                      depth)
            elif not known and hint and (
                    any(kw.arg in _FLAG_NAME_SET
                        for kw in node.keywords)
                    or node.args):
                self.note(node, _UNJUDGED)
            self._mutate_tracked(
                func.args[0], method if known else None, node,
                env, depth)
            return
        if isinstance(func, ast.Name):
            entry = env.get(func.id)
            if entry and entry[0] == "alias":
                hint, method, receiver = entry[1]
                base = receiver.split(".")[0] if receiver else ""
                if method == "update":
                    self.judge_update(
                        node, node.args, node.keywords, env, hint,
                        base, depth)
                elif method == "setdefault":
                    self.judge_setdefault(node, node.args, env,
                                          hint, depth)
                elif any(kw.arg in _FLAG_NAME_SET
                         for kw in node.keywords) or (
                        hint and node.args):
                    self.note(node, _UNJUDGED)
                if receiver and "." not in receiver:
                    self._mutate_tracked(
                        ast.Name(id=receiver), method, node, env,
                        depth)
                return
            if func.id in ("dict", "zip", "list", "tuple", "set",
                           "str", "getattr", "setattr", "print"):
                return
        name = func.id if isinstance(func, ast.Name) else \
            func.attr if isinstance(func, ast.Attribute) else ""
        if not name:
            return
        mergeish = _pure_merge_name(name)
        hint_arg = any(_container_hint(arg, env)
                       for arg in node.args)
        if isinstance(func, ast.Attribute) and _container_hint(
                func.value, env):
            hint_arg = True
        flag_keyword = any(kw.arg in _FLAG_NAME_SET
                           for kw in node.keywords)
        states = [self.eval_mapping(arg, env, depth)
                  for arg in node.args]
        state = _merge_states(states)
        base_names = {_dotted(arg).split(".")[0]
                      for arg in node.args
                      if _dotted(arg)
                      and _container_hint(arg, env)}
        verdict = _state_verdict(state, base_names=base_names,
                                 allow_unjudged=True)
        if verdict == "unmapped_rule" and mergeish and hint_arg:
            self.note(node, verdict)
        elif flag_keyword and mergeish:
            self.note(node, _UNJUDGED)
        elif verdict == _UNJUDGED and mergeish and hint_arg:
            self.note(node, _UNJUDGED)

    def walk_calls(self, node, env, depth=0):
        if node is None:
            return
        for child in ast.walk(node):
            if isinstance(child, ast.Call):
                self.judge_call(child, env, depth)

    # -- assignment judging -----------------------------------
    def _runtime_key_judged(self, node, env, depth=0):
        """True when a runtime subscript key could name a flag.

        A call, a concatenation or format carrying a string
        part, and an ambiguous addition of two runtime values
        could all build the flag name. Arithmetic carrying a
        numeric literal is list indexing and stays clean.
        """
        if isinstance(node, ast.NamedExpr):
            return self._runtime_key_judged(node.value, env,
                                            depth)
        if isinstance(node, ast.Call):
            return True
        if isinstance(node, ast.UnaryOp) and isinstance(
                node.op, (ast.USub, ast.UAdd, ast.Invert)):
            return False
        if isinstance(node, ast.BinOp):
            known_left, left = self.fold(node.left, env, depth)
            known_right, right = self.fold(node.right, env, depth)
            if (known_left and isinstance(left, str)) or (
                    known_right and isinstance(right, str)):
                return True
            if isinstance(node.op, (ast.Sub, ast.Div,
                                    ast.FloorDiv, ast.Pow,
                                    ast.BitOr, ast.BitAnd,
                                    ast.BitXor, ast.LShift,
                                    ast.RShift)):
                return False
            numeric = (known_left and isinstance(
                left, (int, float))
                and not isinstance(left, bool)) or (
                known_right and isinstance(right, (int, float))
                and not isinstance(right, bool))
            return not numeric
        return True

    def judge_target(self, target, value, env, depth=0):
        if isinstance(target, ast.Attribute) \
                and target.attr == "__dict__" and value is not None:
            state = self.eval_mapping(value, env, depth)
            hint = _container_hint(target.value, env)
            base = _dotted(target.value).split(".")[0]
            verdict = _state_verdict(
                state, base_names={base}, allow_unjudged=hint)
            if verdict == "unmapped_rule" or (
                    verdict == _UNJUDGED and hint):
                self.note(target, verdict)
            return
        if isinstance(target, ast.Attribute) \
                and target.attr in _FLAG_NAME_SET:
            state = self.value_state(value, env, depth)
            self.note(target, "unmapped_rule"
                      if state == "literal" else _UNJUDGED)
            return
        if isinstance(target, ast.Subscript):
            if isinstance(target.slice, ast.Slice):
                return
            receiver = _unwrap_receiver(target.value)
            known, key = self.fold(target.slice, env, depth)
            if isinstance(receiver, ast.Call) and isinstance(
                    receiver.func, ast.Name) \
                    and receiver.func.id == "getattr" \
                    and len(receiver.args) >= 2:
                known_name, attr_name = self.fold(
                    receiver.args[1], env, depth)
                if known_name and attr_name == "__dict__":
                    receiver = _unwrap_receiver(receiver.args[0])
                elif known_name:
                    receiver = ast.Constant(value=None)
                else:
                    if not known and _singular_hint(
                            receiver.args[0], env) \
                            and self._runtime_key_judged(
                                target.slice, env, depth):
                        self.note(target, _UNJUDGED)
                    source = _unwrap_receiver(receiver.args[0])
                    if isinstance(source, ast.Name):
                        entry = env.get(source.id)
                        if entry and entry[0] == "mapping":
                            entry[1]["unknown_keys"] = True
                    receiver = ast.Constant(value=None)
            if known and key in _FLAG_NAME_SET:
                state = self.value_state(value, env, depth)
                self.note(target, "unmapped_rule"
                          if state == "literal" else _UNJUDGED)
            elif not known and _singular_hint(receiver, env) \
                    and self._runtime_key_judged(
                        target.slice, env, depth):
                # A runtime string key into a singular rule
                # container could name the flag, however the
                # key is spelled: a name, a concatenation with
                # a string part, a format call, or any call.
                # An arithmetic index carrying a numeric
                # literal, and a plural container keyed by
                # name, are ordinary writes.
                self.note(target, _UNJUDGED)
            if isinstance(receiver, ast.Name):
                entry = env.get(receiver.id)
                if entry and entry[0] == "mapping":
                    state = entry[1]
                    if known and isinstance(key, str):
                        state["entries"][key] = \
                            self.value_state(value, env, depth)
                    elif known:
                        state["entries"][repr(key)] = "other"
                    else:
                        state["unknown_keys"] = True
            return
        if isinstance(target, ast.Starred):
            self.judge_target(target.value, None, env, depth)
            return
        if isinstance(target, (ast.Tuple, ast.List)):
            values = self.seq_nodes(value, env, depth) \
                if value is not None else None
            for pos, elt in enumerate(target.elts):
                paired = values[pos] if values is not None \
                    and pos < len(values) else None
                self.judge_target(elt, paired, env, depth)

    def judge_assign(self, targets, value, env, depth=0):
        for target in targets:
            self.judge_target(target, value, env, depth)
        merge_shaped = (
            isinstance(value, ast.BinOp)
            and isinstance(value.op, ast.BitOr)) or (
            isinstance(value, ast.Dict)
            and any(key is None for key in value.keys)) or (
            isinstance(value, ast.Call)
            and isinstance(value.func, ast.Name)
            and value.func.id == "dict" and bool(value.args)) or (
            self._copy_source(value, env) is not None)
        helper_call = isinstance(value, ast.Call) and isinstance(
            value.func, ast.Name) and value.func.id in self.helpers
        if not (merge_shaped or helper_call):
            # A tracked mapping assigned into a hinted target
            # is the same flag write as the literal mapping or
            # a merge spelling into that target, so its tracked
            # state judges here: unmapped on a known flag
            # entry, unjudged on unknown parts. Into an
            # unhinted name it stays plain data until flow.
            pairs = []
            for target in targets:
                if isinstance(target, (ast.Tuple, ast.List)):
                    values = self.seq_nodes(value, env, depth) \
                        if value is not None else None
                    for pos, elt in enumerate(target.elts):
                        if values is not None \
                                and pos < len(values):
                            pairs.append((elt, values[pos]))
                else:
                    pairs.append((target, value))
            for target, paired in pairs:
                # Only a name target replaces the hinted
                # container itself. A subscript or attribute
                # field write with a known non-flag key is
                # ordinary data, whatever value it carries.
                if not isinstance(target, ast.Name):
                    continue
                if self._copy_source(paired, env) is not None:
                    # A copy producer paired into a hinted
                    # tuple slot judges its source mapping,
                    # as the plain assignment spelling does.
                    if _container_hint(target, env):
                        base = _dotted(target).split(".")[0]
                        verdict = _state_verdict(
                            self.eval_mapping(paired, env, depth),
                            base_names={base}, allow_unjudged=True)
                        if verdict is not None:
                            self.note(paired, verdict)
                    continue
                source = _unwrap_receiver(paired)
                if not isinstance(source, ast.Name):
                    continue
                entry = env.get(source.id)
                if not entry or entry[0] != "mapping":
                    continue
                if not _container_hint(target, env):
                    continue
                base = _dotted(target).split(".")[0]
                verdict = _state_verdict(
                    entry[1], base_names={base},
                    allow_unjudged=True)
                if verdict is not None:
                    self.note(paired, verdict)
            return
        state = self.eval_mapping(value, env, depth)
        if isinstance(value, ast.Call) and isinstance(
                value.func, ast.Name) and value.func.id == "dict" \
                and len(value.args) == 1 and not value.keywords \
                and not any(key in _FLAG_NAME_SET
                            for key in state["entries"]):
            return
        for target in targets:
            # Only a name target replaces the hinted container
            # itself. A subscript or attribute field write is
            # ordinary data whatever producer built the value;
            # judge_target already judged a flag key, a runtime
            # key, and the dict attribute spelling above.
            if not isinstance(target, ast.Name):
                continue
            hint = _container_hint(target, env)
            base = _dotted(target).split(".")[0]
            pure_merge = helper_call and _pure_merge_name(
                value.func.id)
            verdict = _state_verdict(
                state, base_names={base},
                allow_unjudged=hint and (merge_shaped
                                         or pure_merge))
            # Plain data built by a merge spelling judges at
            # flow into a flag write position, not by spelling:
            # the note requires a hinted target, matching the
            # unjudged branch. Tracked state still blocks the
            # later flow through eval_mapping.
            if hint and verdict is not None:
                self.note(value, verdict)

    def bind_walrus(self, node, env, depth=0):
        """Bind walrus targets in one statement expression.

        A walrus rename carries hint and singular flags like
        a plain assignment, and a walrus into a hinted target
        judges like that assignment. Nested function, class,
        and lambda scopes bind their own names, so their
        bodies are not walked here; lambda defaults and
        keyword defaults evaluate in the enclosing scope, so
        a walrus there binds here exactly as a function
        header default does. Source order decides
        reassignment, matching statement order elsewhere.
        """
        if node is None:
            return
        found = []
        stack = [node]
        while stack:
            current = stack.pop()
            if isinstance(current, ast.Lambda):
                stack.extend(current.args.defaults)
                stack.extend(d for d in current.args.kw_defaults
                             if d is not None)
                continue
            if isinstance(current, (ast.FunctionDef,
                                    ast.AsyncFunctionDef,
                                    ast.ClassDef)):
                continue
            if isinstance(current, ast.NamedExpr):
                found.append(current)
            for child in ast.iter_child_nodes(current):
                if not isinstance(child, ast.stmt):
                    stack.append(child)
        found.sort(key=lambda item: (item.lineno,
                                     item.col_offset))
        for item in found:
            self.judge_assign([item.target], item.value, env,
                              depth)
            env[item.target.id] = self.classify(
                item.value, env, depth)

    def bind_target_walrus(self, targets, env, depth=0):
        """Bind walrus targets inside assignment targets.

        A walrus in a subscript target key, a del subscript,
        or an annotation binds in the enclosing scope exactly
        as a value-side walrus does, so box[(thing := leg)]
        carries the hint to a later thing write. Plain name
        targets carry no walrus and bind nothing here.
        """
        for target in targets:
            if target is not None:
                self.bind_walrus(target, env, depth)

    def bind_targets(self, targets, value, env, depth=0):
        for target in targets:
            if isinstance(target, ast.Name):
                env[target.id] = self.classify(value, env, depth)
            elif isinstance(target, (ast.Tuple, ast.List)):
                values = self.seq_nodes(value, env, depth) \
                    if value is not None else None
                for pos, elt in enumerate(target.elts):
                    paired = values[pos] if values is not None \
                        and pos < len(values) else None
                    if isinstance(elt, ast.Name):
                        env[elt.id] = self.classify(
                            paired, env, depth) if paired \
                            is not None else ("unknown", None)
                    elif isinstance(elt, ast.Starred) \
                            and isinstance(elt.value, ast.Name):
                        env[elt.value.id] = ("unknown", None)

    # -- statement walking ------------------------------------
    def walk_body(self, stmts, env, depth=0):
        for stmt in stmts:
            self.stmt(stmt, env, depth)

    def stmt(self, node, env, depth=0):
        if isinstance(node, (ast.FunctionDef,
                             ast.AsyncFunctionDef)):
            # Decorators, defaults, annotations, and the
            # return annotation evaluate in the enclosing
            # scope, so a walrus there binds there.
            header = list(node.decorator_list)
            header += node.args.defaults
            header += [d for d in node.args.kw_defaults
                       if d is not None]
            all_args = (node.args.posonlyargs + node.args.args
                        + node.args.kwonlyargs)
            if node.args.vararg:
                all_args.append(node.args.vararg)
            if node.args.kwarg:
                all_args.append(node.args.kwarg)
            header += [a.annotation for a in all_args
                       if a.annotation is not None]
            if node.returns is not None:
                header.append(node.returns)
            for expr in header:
                self.bind_walrus(expr, env, depth)
                self.walk_calls(expr, env, depth)
            bound = _copy_env(env)
            params = [arg.arg for arg in node.args.posonlyargs]
            params += [arg.arg for arg in node.args.args]
            params += [arg.arg for arg in node.args.kwonlyargs]
            if node.args.vararg:
                params.append(node.args.vararg.arg)
            if node.args.kwarg:
                params.append(node.args.kwarg.arg)
            for name in params:
                bound[name] = ("unknown", None)
            self.walk_body(node.body, bound, depth)
            env[node.name] = ("unknown", None)
            return
        if isinstance(node, ast.ClassDef):
            for expr in (list(node.decorator_list)
                         + list(node.bases)
                         + [kw.value for kw in node.keywords]):
                self.bind_walrus(expr, env, depth)
                self.walk_calls(expr, env, depth)
            self.walk_body(node.body, _copy_env(env), depth)
            env[node.name] = ("unknown", None)
            return
        if isinstance(node, ast.Assign):
            self.judge_assign(node.targets, node.value, env, depth)
            self.bind_walrus(node.value, env, depth)
            self.bind_target_walrus(node.targets, env, depth)
            self.walk_calls(node.value, env, depth)
            self.bind_targets(node.targets, node.value, env, depth)
            return
        if isinstance(node, ast.AnnAssign):
            if node.value is not None:
                self.judge_assign([node.target], node.value, env,
                                  depth)
                self.bind_walrus(node.value, env, depth)
            # The annotation and a subscript target key bind
            # walrus targets even with no value assigned.
            self.bind_walrus(node.annotation, env, depth)
            self.bind_target_walrus([node.target], env, depth)
            if node.value is not None:
                self.walk_calls(node.value, env, depth)
                self.bind_targets([node.target], node.value, env,
                                  depth)
            return
        if isinstance(node, ast.AugAssign):
            self.judge_target(node.target, node.value, env, depth)
            if isinstance(node.op, ast.BitOr):
                state = self.eval_mapping(node.value, env, depth)
                hint = _container_hint(node.target, env)
                base = _dotted(node.target).split(".")[0]
                verdict = _state_verdict(
                    state, base_names={base}, allow_unjudged=hint)
                if hint and verdict is not None:
                    self.note(node, verdict)
            self.bind_walrus(node.value, env, depth)
            self.bind_target_walrus([node.target], env, depth)
            self.walk_calls(node.value, env, depth)
            if isinstance(node.target, ast.Name):
                entry = env.get(node.target.id)
                if isinstance(node.op, ast.Add) and entry \
                        and entry[0] == "const":
                    known, extra = self.fold(node.value, env, depth)
                    if known and isinstance(entry[1], str) \
                            and isinstance(extra, str):
                        env[node.target.id] = (
                            "const", entry[1] + extra)
                        return
                if isinstance(node.op, ast.BitOr) and entry \
                        and entry[0] == "mapping":
                    env[node.target.id] = ("mapping", _merge_states([
                        entry[1],
                        self.eval_mapping(node.value, env, depth)]))
                    return
                env[node.target.id] = ("unknown", None)
            return
        if isinstance(node, (ast.Expr, ast.Return)):
            self.bind_walrus(node.value, env, depth)
            self.walk_calls(node.value, env, depth)
            return
        if isinstance(node, ast.If):
            self.bind_walrus(node.test, env, depth)
            self.walk_calls(node.test, env, depth)
            before = _copy_aliases(env)
            self.walk_body(node.body, env, depth)
            body_aliases = _copy_aliases(env)
            self.walk_body(node.orelse, env, depth)
            other_aliases = _copy_aliases(env) \
                if node.orelse else before
            _merge_copy_aliases(env, body_aliases, other_aliases)
            return
        if isinstance(node, ast.While):
            self.bind_walrus(node.test, env, depth)
            self.walk_calls(node.test, env, depth)
            before = _copy_aliases(env)
            self.walk_body(node.body, env, depth)
            _merge_copy_aliases(env, before, _copy_aliases(env))
            self.walk_body(node.orelse, env, depth)
            return
        if isinstance(node, (ast.For, ast.AsyncFor)):
            self.bind_walrus(node.iter, env, depth)
            self.walk_calls(node.iter, env, depth)
            before = _copy_aliases(env)
            self.bind_target_walrus([node.target], env, depth)
            self.bind_targets([node.target], None, env, depth)
            self.walk_body(node.body, env, depth)
            _merge_copy_aliases(env, before, _copy_aliases(env))
            self.walk_body(node.orelse, env, depth)
            return
        if isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                self.bind_walrus(item.context_expr, env, depth)
                self.walk_calls(item.context_expr, env, depth)
                if item.optional_vars is not None:
                    self.bind_target_walrus(
                        [item.optional_vars], env, depth)
                    self.bind_targets([item.optional_vars], None,
                                      env, depth)
            self.walk_body(node.body, env, depth)
            return
        if hasattr(ast, "Match") and isinstance(node, ast.Match):
            # match_case is neither statement nor expression,
            # so the generic child walk never judged case
            # bodies, guards, or pattern captures. Walk each
            # case as its own branch: subject and guard walrus
            # bind, captures bind unknown on the matched path,
            # and copy aliases merge from before the match and
            # every case end. A wildcard or bare capture case
            # with no guard covers every path, so clearing an
            # alias in every case stays clean; without one the
            # fall-through path joins the merge and keeps an
            # alias bound before the match alive after it.
            self.bind_walrus(node.subject, env, depth)
            self.walk_calls(node.subject, env, depth)
            before = _copy_aliases(env)
            snapshot = dict(env)
            branches = []
            exhaustive = False
            seen_captures = set()
            for case in node.cases:
                # Each case starts from the alias and capture
                # state before the match: only one case runs,
                # so an import or capture in an earlier case
                # must not judge a later case body.
                for name in list(_copy_aliases(env)):
                    if name not in before:
                        env[name] = ("unknown", None)
                for name, kind in before.items():
                    env[name] = (kind, None)
                for name in seen_captures:
                    if name in snapshot:
                        env[name] = snapshot[name]
                    else:
                        env.pop(name, None)
                captures = _pattern_captures(case.pattern)
                seen_captures.update(captures)
                for name in captures:
                    env[name] = ("unknown", None)
                if case.guard is not None:
                    self.bind_walrus(case.guard, env, depth)
                    self.walk_calls(case.guard, env, depth)
                elif _pattern_wildcard(case.pattern):
                    exhaustive = True
                self.walk_body(case.body, env, depth)
                branches.append(_copy_aliases(env))
            if not exhaustive:
                branches.append(before)
            _merge_copy_aliases(env, *branches)
            return
        if isinstance(node, ast.Try) or (
                hasattr(ast, "TryStar")
                and isinstance(node, ast.TryStar)):
            before = _copy_aliases(env)
            self.walk_body(node.body, env, depth)
            branches = [_copy_aliases(env)]
            if node.handlers:
                # A handler runs when the body may not have
                # reached its clearing assignment, so the
                # alias bound before the try may survive it.
                branches.append(before)
            for handler in node.handlers:
                if handler.name:
                    env[handler.name] = ("unknown", None)
                self.walk_body(handler.body, env, depth)
                branches.append(_copy_aliases(env))
            _merge_copy_aliases(env, *branches)
            self.walk_body(node.orelse, env, depth)
            self.walk_body(node.finalbody, env, depth)
            return
        if isinstance(node, ast.Import):
            for alias in node.names:
                bound = alias.asname or alias.name.split(".")[0]
                if alias.name == "copy" or (
                        alias.name.startswith("copy.")
                        and not alias.asname):
                    env[bound] = ("copy_module", None)
                else:
                    env[bound] = ("unknown", None)
            return
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if node.module == "copy" and not node.level \
                        and alias.name in ("copy", "deepcopy"):
                    env[alias.asname or alias.name] = (
                        "copy_function", None)
                elif node.module == "copy" and not node.level \
                        and alias.name == "*":
                    env["copy"] = ("copy_function", None)
                    env["deepcopy"] = ("copy_function", None)
                else:
                    env[(alias.asname or alias.name)
                        .split(".")[0]] = ("unknown", None)
            return
        if isinstance(node, ast.Delete):
            # A walrus in a del subscript key binds before
            # the deletion; a plain name target then unbinds.
            self.bind_target_walrus(node.targets, env, depth)
            for target in node.targets:
                if isinstance(target, ast.Name):
                    env.pop(target.id, None)
            return
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.stmt):
                self.stmt(child, env, depth)
            elif isinstance(child, ast.expr):
                self.bind_walrus(child, env, depth)
                self.walk_calls(child, env, depth)


def _computed_flag_findings(lines):
    """Line index to finding code for computed flag writes."""
    try:
        tree = ast.parse(textwrap.dedent("\n".join(lines)))
    except (SyntaxError, ValueError):
        return {}
    return _ComputedJudge(tree).run()


def _statement_spans(lines, skip=()):
    """Logical statement spans by bracket balance.

    Returns a map from each line index to its statement start
    and end indexes. A statement split across lines inside
    brackets, or with a trailing backslash, is one span, so the
    scanner judges it once as written instead of line by line.
    Prose lines in skip never open or close a span.
    """
    spans = {}
    start = None
    depth = 0
    for index, line in enumerate(lines):
        if index in skip:
            spans[index] = (index, index)
            continue
        if start is None:
            start = index
            depth = 0
        text = re.sub(r"""(['"])(?:(?!\1).)*\1""", "", line)
        text = text.split("#", 1)[0]
        depth += (text.count("(") + text.count("[")
                  + text.count("{") - text.count(")")
                  - text.count("]") - text.count("}"))
        if depth <= 0 and not line.rstrip().endswith("\\"):
            for pos in range(start, index + 1):
                spans[pos] = (start, index)
            start = None
            depth = 0
    if start is not None:
        for pos in range(start, len(lines)):
            spans[pos] = (start, len(lines) - 1)
    return spans


def _config_limit(line):
    """Numeric config limit, key segments found anywhere in the key.

    legsPerLeague, leagueCap, per-league and max_legs all judge.
    capacity and timeout_seconds do not: a segment must match
    whole. A per_ key with a numeric value also judges through
    the older config pattern, per_page included, as a detector
    finding for the annotation programme to judge.
    """
    for quoted, bare in re.findall(
            r"['\"]([\w-]+)['\"]\s*[:=]\s*\d"
            r"|\b([A-Za-z_][\w-]*)\s*[:=]\s*\d", line):
        key = quoted or bare
        spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", key)
        segments = [part for part in
                    re.split(r"[_\-]+", spaced.lower()) if part]
        if _CONFIG_SEGMENTS.intersection(segments):
            return True
        if "per" in segments and _CONFIG_UNITS.intersection(segments):
            return True
    return bool(CONFIG_LIMIT.search(line))


def _reviewer_named(reviewer):
    """A reviewer declaration must name an answerable identity.

    lane317 or a dotted handle names somebody the coordinator can
    verify. anyone, team, agent or peter names nobody checkable,
    and a Peter acceptance belongs in the registry with exact
    words, never in an annotation claim. Named limit: the shape
    is not identity proof. anyone.smith, peter.archibong and
    lane999 pass the shape and land as a warn, never a pass.
    Warns fail by default and the coordinator verifies the named
    reviewer actually accepted before clearing one.
    """
    if not reviewer:
        return False
    lowered = str(reviewer).strip().lower()
    if lowered in GENERIC_REVIEWERS:
        return False
    return bool(re.fullmatch(r"lane\d+", lowered)
                or re.fullmatch(r"[a-z][a-z0-9]+(?:[._-][a-z0-9]+)+",
                                lowered))


def _body_shape(line):
    """Enforcing body shapes with no block action word.

    Filter by assignment, slice assign filter comprehension, a
    removal helper assignment, deletion and an eligibility flag
    write by assignment, setattr or dict update are ordinary ways
    to write the same fence inside a rule condition.
    """
    return bool(FILTER_ASSIGN.search(line)
                or REMOVAL_ASSIGN.search(line)
                or DELETE_STMT.search(line)
                or FLAG_ASSIGN.search(line)
                or _structural_flag_write(line)
                or SET_DIFF_ASSIGN.search(line))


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
        unknown = [key for key in row if key not in DECISION_LOG_KEYS]
        if unknown:
            raise ValueError(
                "%s: unknown key %r refuses; the contract registry "
                "entry key set is closed so authority aliases such "
                "as enforces or rule_power cannot ride in"
                % (rid, unknown[0]))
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

    Bracket depth must stay positive after every line from the
    bound statement up to the target. Once depth returns to zero
    the bound statement has completed, so a later open call, a new
    method, or any other statement can never inherit the mapping.
    A backslash continuation binds only the immediately next line.
    """
    if index == first + 1 and lines[first].rstrip().endswith("\\"):
        return True
    depth = 0
    for pos in range(first, index):
        text = re.sub(r"""(['\"])(?:(?!\1).)*\1""", "", lines[pos])
        depth += (text.count("(") + text.count("[") + text.count("{")
                  - text.count(")") - text.count("]")
                  - text.count("}"))
        if depth <= 0:
            return False
    return depth > 0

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
    if SLICE_CAP.search(line) or _config_limit(line):
        return True
    if HELPER_CAP.search(line) or CAMEL_HELPER_CAP.search(line):
        return True
    if (FLAG_ASSIGN.search(line) or REMOVAL_ASSIGN.search(line)
            or _structural_flag_write(line)):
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
                or _config_limit(condition)
                or ELIGIBILITY_NAME.search(condition)
                or EXCLUSION_CALL.search(condition))


def _body_enforces(text):
    if BLOCK_ACTION.search(text):
        return True
    if _structural_flag_write(text):
        return True
    return any(EMPTYING_ASSIGN.match(line) or _body_shape(line)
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


def _judge(path, number, line, lines, index, registry,
           forced_code=None):
    ann = _annotation_for(lines, index)
    ids = ann["ids"] if ann else None
    effect = ann["effect"] if ann else ""
    base = {"path": path, "line": number, "text": line.strip()[:200],
            "effect": effect or None, "mapped_to": ids or []}
    if ann is None:
        code = forced_code or (
            "provisional_unmapped" if "provisional" in line.lower()
            else "unmapped_rule")
        if code == _UNJUDGED:
            message = (
                "computed rule shape cannot be judged by constant "
                "folding; map it to a registry row carrying Peter "
                "exact words, or rewrite it in a literal shape "
                "the audit can judge")
        else:
            message = (
                "rule bearing statement maps to no registry row; "
                "Peter decision needed: keep, narrow, or remove, "
                "or map it to a registry row carrying his exact "
                "words")
        return dict(base, verdict="block", code=code,
                    message=message)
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
        if not _reviewer_named(ann["reviewer"]):
            return dict(base, verdict="block",
                        code="declared_not_a_rule_pending_review",
                        message="none-not-a-rule declaration blocks "
                                "pending named reviewer acceptance "
                                "with an answerable identity such "
                                "as lane317; %r names nobody "
                                "checkable: %s"
                                % (ann["reviewer"], reason))
        return dict(base, verdict="warn", code="declared_not_a_rule",
                    message="declared not a rule, reviewer %s: %s"
                            % (ann["reviewer"], reason))
    blocks, warns = [], []
    relevance = []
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
            exact_words = set(re.findall(
                r"[a-z]+", (entry.get("exact_words") or "").lower()))
            scope_words = set(re.findall(
                r"[a-z]+", (entry.get("scope") or "").lower()))
            if effect in exact_words:
                relevance.append("effect %s named in the exact "
                                 "words of %s" % (effect, rid))
            elif effect in scope_words:
                relevance.append("effect %s named in the scope of "
                                 "%s" % (effect, rid))
            elif ann["reviewer"] and _reviewer_named(
                    ann["reviewer"]):
                warns.append((
                    "annotation_effect_reviewer_accepted",
                    "effect %s is named in neither the scope nor "
                    "the exact words of %s; reviewer %s acceptance "
                    "is a warn, never a mapped pass, and the "
                    "coordinator verifies that acceptance before "
                    "clearing it" % (effect, rid, ann["reviewer"])))
            elif ann["reviewer"]:
                blocks.append((
                    "annotation_reviewer_identity",
                    "reviewer %r names nobody checkable; relevance "
                    "acceptance needs an answerable identity such "
                    "as lane317, and a Peter acceptance belongs "
                    "in the registry with exact words"
                    % ann["reviewer"]))
            else:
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
    message = "mapped to %s" % ", ".join(unique_ids)
    if relevance:
        message += "; " + "; ".join(relevance)
    return dict(base, verdict="pass", code="mapped_to_peter_row",
                message=message)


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
    spans = _statement_spans(lines, skip)
    computed = _computed_flag_findings(lines)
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
        start, end = spans.get(index, (index, index))
        if start == index and end > index:
            # A logical statement split across lines judges once,
            # as written. In a diff, an added continuation line
            # makes the whole statement eligible, because the
            # added lines introduce the fence.
            joined = "\n".join(lines[start:end + 1])
            span_eligible = judge_indexes is None or any(
                pos in judge_indexes
                for pos in range(start, end + 1))
            if span_eligible and _structural_flag_write(joined):
                number = numbers[index] if numbers else index + 1
                findings.append(_judge(path, number, line, lines,
                                       index, registry))
                covered.update(range(start + 1, end + 1))
                continue
        if eligible and _is_rule_line(line):
            number = numbers[index] if numbers else index + 1
            findings.append(_judge(path, number, line, lines, index,
                                   registry))
            continue
        start, end = spans.get(index, (index, index))
        span_eligible = judge_indexes is None or any(
            pos in judge_indexes for pos in range(start, end + 1))
        hits = [pos for pos in range(start, end + 1)
                if pos in computed]
        if start == index and hits and span_eligible:
            hit = hits[0]
            number = numbers[hit] if numbers else hit + 1
            findings.append(_judge(
                path, number, lines[hit], lines, hit, registry,
                forced_code=computed[hit]))
            covered.update(range(start + 1, end + 1))
    return findings


def scan_text(path, text, registry):
    return scan_lines(path, text.splitlines(), registry)


def _skip_path(path, include_tests=False):
    normalised = (path or "").replace("\\", "/").lstrip("./")
    if normalised == "files/orphan_rule_audit.py":
        return True
    # The pinned directive registry is authority input validated by
    # brief lint, not shipped code. Its scope prose naming a rule
    # class is the mapping source, never an enforced rule itself.
    if normalised == "docs/directive-registry.json":
        return True
    if normalised.endswith((".md", ".rst", ".txt", ".adoc")):
        return True
    if include_tests:
        return False
    return normalised == "files/tests/test_orphan_rule_audit.py"


def scan_diff(diff_text, registry, include_tests=False):
    """Added rule statements, plus rules whose mapping was removed.

    Removed annotations are carried across every hunk of the same
    file, keyed by new-file line number: the bound code lines are
    rejudged wherever the diff shows them, in the removal hunk or
    a later one. Lines the diff does not show cannot be counted,
    so known code lines after the removal are counted in order.
    """
    findings = []
    files = {}
    order = []
    path = None
    chunk = None
    for raw in diff_text.splitlines():
        if raw.startswith("diff --git "):
            path, chunk = None, None
            continue
        if raw.startswith("+++ "):
            path = raw[4:].strip()
            if path.startswith("b/"):
                path = path[2:]
            chunk = None
            continue
        if raw.startswith("@@"):
            match = re.search(r"\+(\d+)", raw)
            chunk = {"lines": [], "numbers": [], "added": set(),
                     "removed_annotations": [],
                     "number": int(match.group(1)) if match else 0}
            if path is not None:
                if path not in files:
                    files[path] = []
                    order.append(path)
                files[path].append(chunk)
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
                    (chunk["number"], removed["lines"]))
        else:
            chunk["lines"].append(raw[1:] if raw.startswith(" ")
                                   else raw)
            chunk["numbers"].append(chunk["number"])
            chunk["number"] += 1
    for path in order:
        if _skip_path(path, include_tests):
            continue
        chunks = files[path]
        eligible = {id(item): set(item["added"]) for item in chunks}
        known = [(item, pos, item["numbers"][pos], item["lines"][pos])
                 for item in chunks
                 for pos in range(len(item["lines"]))]
        added_annotations = []
        for item, pos, number, line in known:
            if pos in item["added"]:
                ann = _parse_annotation(line)
                if ann:
                    added_annotations.append((item, number, ann))
        for item in chunks:
            for position, span in item["removed_annotations"]:
                taken = 0
                for owner, pos, number, line in known:
                    if number < position or taken >= span:
                        continue
                    if not _is_code_line(line):
                        continue
                    taken += 1
                    replaced = any(
                        other is not owner
                        and ann_number < number
                        and number - ann_number <= ann["lines"]
                        for other, ann_number, ann
                        in added_annotations)
                    if not replaced:
                        eligible[id(owner)].add(pos)
        for item in chunks:
            for pos in sorted(item["added"]):
                # An added enforcing body under existing context
                # conditions introduces the fence. Walk outward
                # through enclosing blocks, past a nested non-rule
                # condition, and judge the rule condition found.
                line = item["lines"][pos]
                stmt_start, stmt_end = _statement_spans(
                    item["lines"]).get(pos, (pos, pos))
                joined = "\n".join(
                    item["lines"][stmt_start:stmt_end + 1])
                if not (_body_enforces(joined)
                        or _is_rule_line(line)):
                    continue
                first = item["lines"][stmt_start]
                indent = len(first) - len(first.lstrip())
                for back in range(stmt_start - 1, -1, -1):
                    text = item["lines"][back]
                    if not text.strip() or text.strip().startswith("#"):
                        continue
                    back_indent = len(text) - len(text.lstrip())
                    if back_indent >= indent:
                        continue
                    span = _condition_span(item["lines"], back)
                    if span and _condition_is_rule(span[1]):
                        eligible[id(item)].add(back)
                        break
                    if text.rstrip().endswith(":"):
                        indent = back_indent
                        if indent == 0:
                            break
                        continue
                    break
        for item in chunks:
            findings.extend(scan_lines(
                path, item["lines"], registry, item["numbers"],
                judge_indexes=eligible[id(item)]))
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
    parser.add_argument("--census", action="store_true",
                        help="unpinned census only run, printed "
                             "CENSUS ONLY; never a gate verdict "
                             "and cannot clear a merge")
    parser.add_argument("--fail-on-warn", action="store_true",
                        help="accepted for compatibility; warns fail "
                             "by default")
    parser.add_argument("--allow-warn", action="store_true",
                        help="census reporting only; the merge caller "
                             "must never pass this")
    parser.add_argument("--allow-empty-diff", action="store_true",
                        help="census reporting only; refused in "
                             "pinned gate mode, where an empty diff "
                             "is no change judged and exits 2")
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
            if (args.diff or args.path or args.base) \
                    and not args.registry_sha256 and not args.census:
                raise _UsageError(
                    "--registry-sha256 pin is required in diff, "
                    "base and path gate modes; a fabricated "
                    "registry row cannot stand in unpinned. Use "
                    "--census for an unpinned census only run, "
                    "which is not a gate verdict")
        if (args.allow_warn or args.allow_empty_diff) and not (
                args.census and not args.registry_sha256):
            raise _UsageError(
                "--allow-warn and --allow-empty-diff are census "
                "reporting only; in pinned gate mode warns fail "
                "and an empty diff refuses, so the merge caller "
                "line must carry neither flag. Use --census for "
                "a census only run, which is not a gate verdict")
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
    result["census_only"] = bool(args.census
                                 and not args.registry_sha256)
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        if result["census_only"]:
            print("CENSUS ONLY: registry unpinned; this is not a "
                  "gate verdict and cannot clear a merge.")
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
