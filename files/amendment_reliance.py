"""Shared amendment reliance definitions, coordinator proof tools.

Single source for the definitions lanes 665, 670, and 676 left as
named limits before a real amendment record or registry bundle is
judged. Both coordinator tools and their tests import from here, so
a definition cannot drift between a tool and its fixture.

Naming decision, lane712, recorded here and in both tool
docstrings. files/amendment_entry_registry_validator.py judges the
186 row amendment entry fixture registry (lane 644 construction,
external binding amendment_entry_registry_sha256).
files/amendment_registry_validator.py is reserved for the separate
104 row lane 612 registry validator under
amendment_registry_sha256. That file does not exist yet and must
not be created as an alias or copy of the entry validator: a second
import path for one tool would split hash binding and review
evidence across two names. No rename is made, because both current
names are already bound in merged packets, plans, and live copies,
and no safe alias was proven. files/amendment_evaluator.py judges
one amendment-record-1 record against its bundle. The three names
are three different judgements and are never interchangeable.

Probe denominator convention probe-denominator-lines-1, the one
definition for validator, evaluator, tests, and packets. A probe
output is UTF-8 lines. Blank lines never count. total_executions
is the count of non-blank lines. shape_executions,
cell_executions, and judge_executions count non-blank lines
carrying a whitespace-delimited token shape=<value>, cell=<value>,
or judge=<value> with a non-empty value; a marker buried inside a
longer word, such as xshape=, never counts. unjudged_count and
not_run_count count lines carrying the exact token
result=unjudged or result=not_run. A real probe output in any
other line shape does not pass by approximation: the denominator
finding names the mismatch against this convention.

Control identifier prefixes, exact. A lawful control identifier
matches C-LAW-<digits> and a banned control identifier matches
C-BAN-<digits>, whole string, nothing before or after. Any other
identifier shape is unclassified and the evaluator names it as a
finding; it is never guessed lawful or banned from a loose prefix
and never silently ignored.

This module is outside the gate manifest. No pipeline, booker,
watcher, census, release gate, or delivery path imports it. It
opens no file and reads no clock, environment, network, or
subprocess.
"""

import hashlib
import json
import re

ENTRY_REGISTRY_VALIDATOR_FILE = (
    "files/amendment_entry_registry_validator.py")
RESERVED_REGISTRY_VALIDATOR_FILE = (
    "files/amendment_registry_validator.py")
EVALUATOR_FILE = "files/amendment_evaluator.py"

PROBE_DENOMINATOR_CONVENTION = "probe-denominator-lines-1"

# Lane1838: end of string anchor, never dollar. Dollar matches
# before a final newline, so an identifier with a trailing newline
# read as exact and echoed raw into findings. Exact is whole
# string, nothing before or after, and call sites use fullmatch.
_CONTROL_ID_RE = re.compile(r"C-(LAW|BAN)-[0-9]+\Z")
_MARKER_RES = {
    field: re.compile(r"(?:^|\s)%s=([^\s]+)" % marker)
    for field, marker in (("shape_executions", "shape"),
                          ("cell_executions", "cell"),
                          ("judge_executions", "judge"))
}
_RESULT_RES = {
    "unjudged_count": re.compile(r"(?:^|\s)result=unjudged(?:\s|$)"),
    "not_run_count": re.compile(r"(?:^|\s)result=not_run(?:\s|$)"),
}


def classify_control_id(control_id):
    """Lawful, banned, or None for unclassified, exact prefixes."""
    if not isinstance(control_id, str):
        return None
    match = _CONTROL_ID_RE.fullmatch(control_id)
    if match is None:
        return None
    return "lawful" if match.group(1) == "LAW" else "banned"


def control_id_length_bucket(control_id):
    """Coarse length class for an unclassified control identifier.

    Lane741: the finding withholds the raw identifier and must not
    print its exact length either, or a length oracle remains.
    Only the class below is ever printed.
    """
    if not isinstance(control_id, str):
        return "non-string"
    length = len(control_id)
    if length == 0:
        return "empty"
    for low, high in ((1, 8), (9, 16), (17, 32), (33, 64),
                      (65, 128)):
        if low <= length <= high:
            return "%d to %d" % (low, high)
    return "over 128"


class ProbeOutputNotUtf8(ValueError):
    """Probe output bytes are not valid UTF-8, lane729.

    Named refusal instead of a bare decode error: the denominator
    cannot recount, the finding names the convention, and no raw
    bytes are echoed.
    """


def recount_probe_denominator(output_bytes):
    """Recount one probe output under probe-denominator-lines-1."""
    try:
        text = output_bytes.decode("utf-8")
    except (UnicodeDecodeError, AttributeError):
        raise ProbeOutputNotUtf8(
            "probe output bytes are not valid UTF-8; the "
            "denominator cannot recount under "
            + PROBE_DENOMINATOR_CONVENTION
            + " and no raw bytes are echoed") from None
    lines = [line for line in text.splitlines() if line.strip()]
    recount = {
        field: sum(1 for line in lines if pattern.search(line))
        for field, pattern in _MARKER_RES.items()
    }
    recount["total_executions"] = len(lines)
    for field, pattern in _RESULT_RES.items():
        recount[field] = sum(1 for line in lines if pattern.search(line))
    return recount


# Nesting depth cap, lane741. Depth counts nested containers,
# root included; scalars add nothing. A real registry artefact
# nests about five deep and a record schema under ten, so 256
# carries wide headroom for lawful shapes while keeping every
# parser, walk, and encoder in both tools far from the Python
# recursion limit, even inside a deep caller stack. It also
# stays above the duplicate scanner cap of 200, so a duplicate
# at depth 210 keeps its placeholder refusal instead of turning
# into a depth refusal. Beyond the cap the artefact refuses by
# name before judgement; nothing is judged, granted, or echoed.
MAX_NESTING_DEPTH = 256


class NestingTooDeep(ValueError):
    """Artefact nesting exceeds MAX_NESTING_DEPTH, lane741.

    Named refusal instead of a RecursionError crash in a parser
    or walk: judgement stops, grants stay false, and no part of
    the nested value is echoed.
    """

    def __init__(self):
        super().__init__(
            "nesting deeper than %d containers refuses before "
            "judgement; no part of the nested value is echoed"
            % MAX_NESTING_DEPTH)


def check_json_text_depth(text):
    """Return the bracket depth of JSON text, or refuse by name.

    Iterative scan before either strict parser runs, so hostile
    nesting meets the cap before parser recursion. Brackets
    inside strings never count. Malformed text is not judged
    here; the strict parser still refuses it by its own name.
    """
    depth = 0
    deepest = 0
    in_string = False
    escaped = False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char in "[{":
            depth += 1
            if depth > MAX_NESTING_DEPTH:
                raise NestingTooDeep()
            deepest = max(deepest, depth)
        elif char in "]}":
            if depth > 0:
                depth -= 1
    return deepest


def _is_container(item):
    return isinstance(item, (dict, list, tuple))


def _container_children(item):
    if isinstance(item, dict):
        return list(item.values())
    if isinstance(item, (list, tuple)):
        return list(item)
    return None


def substructure_summary(value, is_flagged):
    """Per-container (height, flagged reachable), by identity.

    Lane773. A direct caller can hand over a shared graph, one
    list referenced twice at each of many levels; parsed JSON
    is a tree and cannot share references. Visiting once per
    reference costs visits exponential in depth, so each
    distinct container is judged once here. Height is depth
    independent: one plus the tallest child height, scalars
    zero, and unbounded (infinite) when a cycle is reachable,
    so an occurrence walk adds its parent depth to the height
    and a shallow pass can never memoise as a deep pass.
    Flagged means is_flagged holds for the container or any
    reachable child; it is exact whenever height is finite,
    and a flagged or unbounded subtree is never pruned by the
    walks, so inexactness inside a cycle cannot hide a finding.
    The summary lives for one call only: mutation between
    calls is rejudged, and no value is echoed. Returns the
    summary with the pinned container references; the caller
    holds the pins while it reads identities, so a freed
    container identity can never be reused by a fresh object
    from an exotic container subclass and read as summarised.
    """
    summary = {}
    pinned = {}
    visiting = set()
    stack = [(value, False)]
    while stack:
        item, expanded = stack.pop()
        children = _container_children(item)
        if children is None:
            continue
        identity = id(item)
        if not expanded:
            if identity in summary or identity in visiting:
                continue
            visiting.add(identity)
            pinned[identity] = item
            stack.append((item, True))
            for child in children:
                if _is_container(child):
                    stack.append((child, False))
            continue
        visiting.discard(identity)
        height = 1
        flagged = bool(is_flagged(item))
        for child in children:
            if is_flagged(child):
                flagged = True
            if not _is_container(child):
                continue
            child_summary = summary.get(id(child))
            if child_summary is None:
                # Still visiting: a cycle back to an ancestor.
                # Height is unbounded, as the old walk found by
                # descending laps until it met the cap.
                height = float("inf")
                continue
            child_height, child_flagged = child_summary
            flagged = flagged or child_flagged
            height = max(height, child_height + 1)
        summary[identity] = (height, flagged)
    return summary, pinned


def check_value_depth(value):
    """Return the container depth of a Python value, or refuse.

    Iterative over distinct containers, lane773, so a deep,
    cyclic, or shared direct-caller value meets the cap by
    name instead of recursing into a crash or visiting once
    per reference. A cycle has unbounded height and refuses
    the same way the old lap-by-lap descent met the cap.
    """
    if not _is_container(value):
        return 0
    summary, _pinned = substructure_summary(
        value, lambda item: False)
    height = summary[id(value)][0]
    if height > MAX_NESTING_DEPTH:
        raise NestingTooDeep()
    return height


class _ScanStop(Exception):
    """Internal: duplicate scanner reached malformed or deep text."""


# Duplicate scanner coverage, lane729. The JSON pairs hook receives
# no path, so this narrow scanner tracks object nesting, array
# indices, and decoded key names over the artefact text both tools
# accept, and returns each duplicate key with its parent path. It
# stops at the first malformed token or beyond the depth cap and
# returns the duplicates found so far; the strict parser still
# refuses the artefact, and a duplicate the scanner could not reach
# falls back to the placeholder locator in each tool. Key names in
# the returned paths are raw: each tool formats the locator through
# its own closed schema allowlist, so a secret used as a key name
# never echoes.
_DUPLICATE_SCAN_DEPTH_CAP = 200
_STRING_DECODER = json.JSONDecoder()


def duplicate_key_paths(text):
    """Duplicate keys as (parent path tuple, key) in document order.

    Parent path segments are decoded object keys (str) and array
    indices (int). Malformed text returns the duplicates found
    before the fault; judgement refusal stays with the parser.
    Text nested beyond MAX_NESTING_DEPTH raises NestingTooDeep
    by name, lane741, before the recursive scan starts.
    """
    check_json_text_depth(text)
    found = []
    length = len(text)

    def skip_space(pos):
        while pos < length and text[pos] in " \t\r\n":
            pos += 1
        return pos

    def scan_string(pos):
        try:
            value, end = _STRING_DECODER.raw_decode(text, pos)
        except ValueError:
            raise _ScanStop()
        if not isinstance(value, str):
            raise _ScanStop()
        return value, end

    def scan_value(pos, path, depth):
        if depth > _DUPLICATE_SCAN_DEPTH_CAP:
            raise _ScanStop()
        pos = skip_space(pos)
        if pos >= length:
            raise _ScanStop()
        char = text[pos]
        if char == "{":
            return scan_object(pos, path, depth)
        if char == "[":
            return scan_array(pos, path, depth)
        if char == '"':
            return scan_string(pos)[1]
        end = pos
        while end < length and text[end] not in ",}] \t\r\n":
            end += 1
        if end == pos:
            raise _ScanStop()
        return end

    def scan_object(pos, path, depth):
        pos = skip_space(pos + 1)
        seen = set()
        if pos < length and text[pos] == "}":
            return pos + 1
        while True:
            pos = skip_space(pos)
            if pos >= length or text[pos] != '"':
                raise _ScanStop()
            key, pos = scan_string(pos)
            if key in seen:
                found.append((path, key))
            seen.add(key)
            pos = skip_space(pos)
            if pos >= length or text[pos] != ":":
                raise _ScanStop()
            pos = scan_value(pos + 1, path + (key,), depth + 1)
            pos = skip_space(pos)
            if pos < length and text[pos] == ",":
                pos += 1
                continue
            if pos < length and text[pos] == "}":
                return pos + 1
            raise _ScanStop()

    def scan_array(pos, path, depth):
        pos = skip_space(pos + 1)
        if pos < length and text[pos] == "]":
            return pos + 1
        index = 0
        while True:
            pos = scan_value(pos, path + (index,), depth + 1)
            index += 1
            pos = skip_space(pos)
            if pos < length and text[pos] == ",":
                pos += 1
                continue
            if pos < length and text[pos] == "]":
                return pos + 1
            raise _ScanStop()

    try:
        scan_value(0, (), 0)
    except _ScanStop:
        pass
    return found


def _canonical_json_bytes(value):
    # Lane741: the encoder recurses, so the cap is checked first.
    # The two callers pass module constants about four deep; a
    # deep direct value refuses by name instead of crashing.
    # Lane773: the check costs distinct containers; the bytes
    # are the expanded value, so a shared graph encodes at its
    # expanded size by construction and no memo shrinks them.
    check_value_depth(value)
    text = json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)
    return (text + "\n").encode("utf-8")


def _sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


SS_CASE_REGISTRY = [{'name': 'summary quote in place of whole quote', 'shape_id': 'SS01'},
 {'name': 'blank header field or silent block', 'shape_id': 'SS02'},
 {'name': 'candidate dead dirty or mismatched head',
  'shape_id': 'SS03'},
 {'name': 'missing row part', 'shape_id': 'SS04'},
 {'name': 'probe or expectation after freeze', 'shape_id': 'SS05'},
 {'name': 'held count informs the amendment', 'shape_id': 'SS06'},
 {'name': 'permission inside a row', 'shape_id': 'SS07'},
 {'name': 'bare half cell guessed', 'shape_id': 'SS08'},
 {'name': 'equal or reversed timestamps', 'shape_id': 'SS09'},
 {'name': 'hash or supersede chain mismatch', 'shape_id': 'SS10'},
 {'name': 'lawful control banned', 'shape_id': 'SS11'},
 {'name': 'signed record edited in place', 'shape_id': 'SS12'}]


def ss_case_registry_sha256():
    return _sha256_hex(_canonical_json_bytes(SS_CASE_REGISTRY))


ENTRY_REGISTRY_CONSTANTS = {'acceptance_rule': 'Identifier-for-identifier judgement across exact '
                    'delta, layer, exit, derived kind, named field, '
                    'exact stopped or void line where one derives, '
                    'printed line comparison, and repair code. A right '
                    'verdict with the wrong field, kind, line, or '
                    'repair has not caught the row.',
 'alias_map': {},
 'baseline_id': 'B0',
 'construction_rules': ['one_delta_per_row',
                        'refusal_no_entry_verdict',
                        'stopped_resign_and_print_derived',
                        'void_sign_then_move_signed_fact',
                        'v16_only_signed_bytes_edited',
                        'printed_line_never_derives_entry',
                        'signed_bytes_never_edited_as_repair'],
 'identifier_rule': 'Identifiers are never reused or renamed after '
                    'this registry is fixed. A new fault shape takes '
                    'the next free identifier in its family under a '
                    'new registry revision and hash, with a recount '
                    'and every execution rerun.',
 'layer_exit_map': {'CONTROL': {'derived_kind': 'complete_or_stopped',
                                'exit_code': '0_or_1'},
                    'REFUSAL': {'derived_kind': None, 'exit_code': 2},
                    'STOPPED': {'derived_kind': 'stopped',
                                'exit_code': 1},
                    'VOID': {'derived_kind': 'void', 'exit_code': 1}},
 'repair_codes': {'NONE': 'Lawful control with no repair.',
                  'RA': 'Fix the named field before signing and '
                        're-sign the whole record.',
                  'RB': 'Restore the exact lane 630 value, scope, '
                        'wording, or boundary.',
                  'RC': 'Stop for a named amendment or a superseding '
                        'entry record before further code.',
                  'RD': 'Stop for security review of the path or '
                        'output boundary and never widen the boundary '
                        'to pass.',
                  'RE': 'File a superseding entry record whole; code '
                        'must not start or continue on the void '
                        'record.',
                  'RF': 'Recompute from the named bytes, commit, '
                        'listing, or readback; a copied summary value '
                        'never repairs.',
                  'RG': 'Requires Peter recorded words naming the '
                        'downside and expiry where lane 630 requires '
                        'them.',
                  'RH': 'Stop and reclassify the slot before freeze or '
                        'further code, with count, digest, sync, and '
                        'rollback named.'}}


def entry_registry_constants_sha256():
    return _sha256_hex(
        _canonical_json_bytes(ENTRY_REGISTRY_CONSTANTS))
