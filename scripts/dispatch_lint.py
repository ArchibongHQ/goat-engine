#!/usr/bin/env python3
"""Combined coordinator pre-spawn dispatch lint. Lane 248, repaired lane 277,
integrated as an isolated checker in lane 846.

One command the coordinator runs on every lane brief before spawning.
It joins two slices, it does not replace them:

- S7 plan-first slice, plan_brief_lint.py beside this file. The brief is
  BRIEF.md inside its own lane plan folder, the Plan line binds that
  plan, cited rows and quoted words match the plan, summary is
  labelled non-authoritative, Plan-first status is new, and the five
  Gstack fields are evidence pointers in real shapes. Backfilled is a
  historical record state, never a dispatchable brief; every dispatch,
  including a replacement lane, is new with fresh proof fields. The
  S7 slice alone is never a dispatch pass.
- S1 registry slice, scripts/brief_lint.py in the merged repo against
  docs/directive-registry.json. Cited rows exist, quotes match the
  registry character for character, unknown and partial rows carry
  their recorded substance, artefact lines copy the registry row,
  superseded rows cite their superseding row.

Pinned paths: production dispatch uses the merged repo paths below and
nothing else. There is no environment override. Command line override
paths refuse unless --allow-test-overrides is given, a flag the
coordinator procedure never uses; it exists for replay tests with a
fixture registry. Until the registry merges, the pinned paths do not
exist and dispatch refuses fail closed by name. That is the honest
state, not a workaround.

Registry and checker pair: the brief carries Registry sha256 and
Registry checker sha256 lines. Both must equal the exact bytes the
checker actually ran. Production also pins the S1 pair reviewed at
combined registry branch restack/pr1203-registry-combine-20261230, registry hash beginning 352713c5 and checker hash
beginning 649a716d, Peter D34 Option A approval 30 Dec 2026 20:45 WAT and D35 built quotas and D36 engineering proof row. A different production registry is stale and
refuses. A checker hash beginning 18aba4ac, f4413348, bedea786, 23cefd3f or 741097de is superseded
and refuses by name. Each cited row also carries an Exact words
sha256 line: the recomputed hash for an exact row, the registry
verbatim hash for a partial row, and null for an unknown row. An
unknown row presented as exact or partial is reconstructed wording
and refuses here as well as in the registry slice.

Replay record: --replay-record PATH appends one canonical JSON line
binding lane, owner, successor, dispatch stamp, verdict and sha256
for brief, plan, registry, registry checker, plan slice and this
dispatch checker to the exact bytes checked. The file is append-only
and append holds an exclusive lock across read, check and write. An
exact duplicate record is idempotent and adds no line. The same lane
and brief hash with any different binding refuses as a replay
mismatch and appends nothing. A malformed existing line, a duplicate
JSON key, a record outside the closed shape, invalid UTF-8, or a file
not ending in a newline, the torn-append shape, refuses by name and
appends nothing, so existing evidence is never concatenated over or
destroyed. Invalid UTF-8 in the brief refuses by name with exit 2.
Duplicate label variants of the registry pair, rows, exact-words and
artefact lines refuse beside the exact lines. A pass record binds
all six hashes; a null hash on a pass verdict is malformed and
refuses, so a fabricated pass record with null hashes appends
nothing. Append alone is never proof: append binds what the caller
built, and --verify-replay PATH recomputes the current hashes and
refuses unless the exact record is present, which is the binding
check. A CRLF terminated replay file stays readable. A replay
record is evidence of a lint run only. It does not dispatch an
agent.

Production caller absent: no repository code spawns lanes, and this
checker is isolated until the coordinator wiring window runs it
before a real spawn, records refusal and pass hashes, and the lane
verifies them first. Dispatch proof is not claimed before then, and
a lint pass must never be read as a runtime-enforced dispatch gate.

Hashes: the checker emits sha256 for brief, plan, registry and the
registry lint it actually ran, on pass and on refusal. Coordinator
pass-hash record packet: before spawn the coordinator records the
pass line, the four hashes and the Nigerian time in the lane plan
check-in, and the spawn message carries the same hashes. The lane
runs this checker first with all four --expect-*-sha256 values from
that record together; any expect flag present requires all four, a
subset refuses naming the unsupplied values, a hash mismatch refuses
by name and the lane does not start. Any edit to brief or plan after
the pass needs a fresh lint run and a fresh pass-hash record, because
the binding holds only for the exact bytes linted. The coordinator
writes BRIEF.md; the lane owner appends plan check-ins. Nobody edits
the other artefact to make a pass.

Test flag: --allow-test-overrides exists for replay only. Behind it
the resolved registry path, symlinks followed, must be
fixture-registry.json beside this checker or a path under a
temporary folder, and the resolved lint path must sit under a
temporary folder or match the known S1 worktree shape
lane<number>-worktree/scripts/brief_lint.py; anything else refuses
fail closed. Every run behind the flag prints a TEST-ONLY banner,
the pass line reads TEST PASS ONLY and never BRIEF COMPLETE, registry
output carrying that production pass phrase, with space, hyphen,
underscore or punctuation runs between the two words, is suppressed
behind the banner, and a pass with that banner never dispatches a
lane. Copying a test command into real dispatch therefore cannot
clear a brief.

Live gate packet, not done here: S1 registry merges first, this
checker is re-pinned to the merged pair in its slot, coordinator runs
it on every real brief with refusal recorded, three real briefs with
one planless refusal recorded and corrected pass hashes before
spawn, and one replacement rehydration with no repeated done work
and no missed pending item. Permanent is not claimed until then.

Fail closed: a missing, hung or unreadable registry slice refuses by
name. A brief never passes on one slice alone. Lane 231 outcome gate
owns ship refusal at booking and delivery and consumes this result;
this checker owns brief completeness only.

Usage:
    dispatch_lint.py BRIEF.md
    dispatch_lint.py --replay-record dispatch-replay.jsonl BRIEF.md
    dispatch_lint.py --verify-replay dispatch-replay.jsonl BRIEF.md
    dispatch_lint.py --allow-test-overrides --registry-lint PATH \
        --registry PATH BRIEF.md

Exit 0 complete, exit 2 incomplete with every gap named by slice.
"""
import argparse
try:
    import fcntl
except ImportError:  # non-POSIX host: append refuses by name below
    fcntl = None
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from plan_brief_lint import _label_variant_count
from plan_brief_lint import lint_brief as s7_lint

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PINNED_REGISTRY_LINT = os.path.join(_REPO_ROOT, "scripts", "brief_lint.py")
PINNED_REGISTRY_JSON = os.path.join(
    _REPO_ROOT, "docs", "directive-registry.json")
# Pair re-pinned 30 Dec 2026 for Peter D32 approval and the
# main signed final row renumbered D33 on restack.
PINNED_REGISTRY_SHA256 = (
    "352713c5f98a9dfdf1a04be9c9fd1a00a00b9fd791d88df30a45a96681eb24fd")
PINNED_REGISTRY_CHECKER_SHA256 = (
    "c609b63ebf8c874fa46a9ccf64c58203d64bc8b00e7cdbcd098fd8c2bd39db59")
SUPERSEDED_CHECKER_PREFIXES = ("18aba4ac", "f4413348", "bedea786",
                               "23cefd3f", "741097de")
# Backwards-compatible names for importers; values are the pinned paths.
DEFAULT_REGISTRY_LINT = PINNED_REGISTRY_LINT
DEFAULT_REGISTRY_JSON = PINNED_REGISTRY_JSON


def sha256_of(path):
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


def artefact_hashes(brief_path, lint_path, registry_path):
    plan_path = None
    try:
        with open(brief_path, "rb") as f:
            for raw in f:
                line = raw.decode("utf-8", errors="replace")
                if line.startswith("Plan:"):
                    value = line[len("Plan:"):].strip()
                    if re.fullmatch(r"(~/\S+|/\S+)/PLAN\.md", value):
                        plan_path = os.path.expanduser(value)
                    break
    except OSError:
        pass
    return {
        "brief": sha256_of(brief_path),
        "plan": sha256_of(plan_path) if plan_path else None,
        "registry": sha256_of(registry_path),
        "registry_lint": sha256_of(lint_path),
    }


def _field_values(text, label):
    prefix = label + ":"
    return [line[len(prefix):].strip() for line in text.splitlines()
            if line.startswith(prefix)]


def _single_hash_line(text, label, problems):
    values = _field_values(text, label)
    if _label_variant_count(text.splitlines(), label) != 1:
        problems.append(
            f"{label.lower()} line must appear exactly once with no "
            "label variant beside the exact line")
    if len(values) != 1 or not re.fullmatch(r"[0-9a-f]{64}", values[0] if values else ""):
        problems.append(
            f"{label.lower()} line must appear exactly once with one "
            "64 character lowercase sha256 value")
        return None
    return values[0]


def pair_problems(text, lint_path, registry_path, allow_test_overrides=False):
    """Bind the brief registry and checker pair to the bytes actually run."""
    problems = []
    brief_registry = _single_hash_line(text, "Registry sha256", problems)
    brief_checker = _single_hash_line(
        text, "Registry checker sha256", problems)
    actual_registry = sha256_of(registry_path)
    actual_checker = sha256_of(lint_path)
    for label, value in (("brief registry checker", brief_checker),
                         ("registry checker", actual_checker)):
        if value and value.startswith(SUPERSEDED_CHECKER_PREFIXES):
            problems.append(
                f"superseded registry checker hash refused: {label} "
                f"hash begins {value[:8]}, re-pin to the reviewed pair")
    if brief_registry and actual_registry and brief_registry != actual_registry:
        problems.append(
            "registry sha256 mismatch: brief pair does not match the "
            "registry bytes actually run, stale registry or wrong pair, "
            "fresh lint against the current registry required")
    if brief_checker and actual_checker and brief_checker != actual_checker:
        problems.append(
            "registry checker sha256 mismatch: brief pair does not match "
            "the checker bytes actually run, wrong pair, fresh lint "
            "against the current checker required")
    if not allow_test_overrides:
        if actual_registry and actual_registry != PINNED_REGISTRY_SHA256:
            problems.append(
                "stale registry refused: production registry hash does "
                "not match the pinned S1 pair, merge record re-pin "
                "required before dispatch")
        if actual_checker and actual_checker != PINNED_REGISTRY_CHECKER_SHA256:
            problems.append(
                "registry checker refused: production checker hash does "
                "not match the pinned S1 pair, merge record re-pin "
                "required before dispatch")
    return problems


def row_problems(text, registry_path):
    """Refuse missing rows and reconstructed unknown wording by name.

    The S1 slice remains the authority for quote character matching.
    This precheck binds status and exact-words hash lines so an
    unknown row can never ride through as an exact quote.
    """
    if not os.path.isfile(registry_path):
        return []
    try:
        with open(registry_path, encoding="utf-8") as handle:
            registry = json.load(handle)
        rows = {row["id"]: row for row in registry["rows"]}
    except (OSError, ValueError, KeyError, TypeError) as error:
        return [f"directive registry unreadable for row binding: {error}"]
    problems = []
    if _label_variant_count(text.splitlines(), "Registry rows") != 1:
        problems.append(
            "registry rows line must appear exactly once with no "
            "label variant beside the exact line")
    cited = []
    for value in _field_values(text, "Registry rows"):
        cited.extend(re.findall(r"\bD\d+\b", value))
    if len(cited) != len(set(cited)):
        problems.append("registry rows line cites a row more than once")
    for row_id in cited:
        row = rows.get(row_id)
        if row is None:
            problems.append(
                f"registry row {row_id} cited in brief does not exist "
                "in the registry actually run")
            continue
        status = row.get("verbatim_status")
        blocks = re.findall(
            rf"^> \[{row_id} (exact|partial|verbatim unknown)\] ?(.*)$",
            text, re.MULTILINE)
        if len(blocks) != 1:
            problems.append(
                f"registry row {row_id} must carry exactly one quote "
                f"block in brief, found {len(blocks)}")
            continue
        kind, payload = blocks[0]
        hash_values = _field_values(text, f"Exact words sha256 ({row_id})")
        if _label_variant_count(
                text.splitlines(),
                f"Exact words sha256 ({row_id})") != 1:
            problems.append(
                f"exact words sha256 ({row_id}) line must appear "
                "exactly once with no label variant beside it")
            continue
        if len(hash_values) != 1:
            problems.append(
                f"exact words sha256 ({row_id}) line must appear "
                "exactly once in brief")
            continue
        stated_hash = hash_values[0]
        if status == "unknown":
            if kind != "verbatim unknown":
                problems.append(
                    f"registry row {row_id} is unknown verbatim and "
                    "must not be presented as exact or partial, "
                    "reconstructed wording refuses")
            if stated_hash != "null":
                problems.append(
                    f"exact words sha256 ({row_id}) must read null "
                    "for an unknown row, no source hash is claimed")
        elif status in ("exact", "partial"):
            if kind != status:
                problems.append(
                    f"registry row {row_id} is {status} in the registry "
                    f"but the brief quote block reads {kind}")
            quoted = re.match(r'"([^"]*)"', payload.strip())
            if not quoted:
                problems.append(
                    f"registry row {row_id} quote block must carry the "
                    "quoted words in double quotes")
            elif status == "exact":
                recomputed = hashlib.sha256(
                    quoted.group(1).encode("utf-8")).hexdigest()
                if stated_hash != recomputed or \
                        stated_hash != row.get("verbatim_sha256"):
                    problems.append(
                        f"exact words sha256 ({row_id}) does not match "
                        "the quoted words and registry verbatim hash")
            elif stated_hash != row.get("verbatim_sha256"):
                problems.append(
                    f"exact words sha256 ({row_id}) does not match "
                    "the registry verbatim hash for the partial row")
        else:
            problems.append(
                f"registry row {row_id} has unrecognised verbatim "
                f"status {status!r}, dispatch refuses")
        artefact = _field_values(text, f"Artefact field ({row_id})")
        if _label_variant_count(
                text.splitlines(), f"Artefact field ({row_id})") > 1:
            problems.append(
                f"artefact field ({row_id}) line must appear at most "
                "once with no label variant beside the exact line")
        if row.get("artefact_field") and artefact != [row["artefact_field"]]:
            problems.append(
                f"artefact field ({row_id}) must copy the registry "
                "row exactly once")
    return problems


def registry_slice(brief_path, lint_path, registry_path, timeout=60):
    """Run the S1 registry lint. Returns (problems, output_lines)."""
    if not os.path.isfile(lint_path):
        return [f"registry lint unavailable, dispatch refuses fail closed: {lint_path}"], []
    if not os.path.isfile(registry_path):
        return [f"directive registry unavailable, dispatch refuses fail closed: {registry_path}"], []
    try:
        proc = subprocess.run(
            [sys.executable, lint_path, "--registry", registry_path, brief_path],
            capture_output=True, text=True, errors="replace", timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return [f"registry lint timed out after {timeout} seconds, "
                "dispatch refuses fail closed"], []
    except OSError as error:
        return [f"registry lint could not run, dispatch refuses fail closed: {error}"], []
    lines = [line for line in (proc.stdout + proc.stderr).splitlines() if line.strip()]
    if proc.returncode == 0:
        return [], lines
    problems = []
    for line in lines:
        cleaned = line.strip()
        for prefix in ("FAIL ", "- "):
            if cleaned.startswith(prefix):
                cleaned = cleaned[len(prefix):].strip()
        if cleaned and not cleaned.startswith(("BRIEF", "PASS")):
            problems.append(cleaned)
    if not problems:
        problems = [f"registry lint refused with exit {proc.returncode} and no named gap"]
    return problems, lines


def dispatch_lint(brief_path, lint_path=PINNED_REGISTRY_LINT,
                  registry_path=PINNED_REGISTRY_JSON,
                  allow_test_overrides=False, timeout=60):
    """Returns (s7_problems, registry_problems, registry_output)."""
    try:
        with open(brief_path, encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as error:
        return ([f"brief unreadable, not valid utf-8 text, dispatch "
                 f"refuses by name: {error}"], [], [])
    s7_problems = s7_lint(text, brief_path=brief_path)
    override_problems = []
    if not allow_test_overrides:
        if os.path.abspath(os.path.expanduser(lint_path)) != PINNED_REGISTRY_LINT:
            override_problems.append(
                "registry lint override refused: production dispatch pins "
                f"{PINNED_REGISTRY_LINT}, overrides need the test flag the "
                "coordinator procedure never uses")
        if os.path.abspath(os.path.expanduser(registry_path)) != PINNED_REGISTRY_JSON:
            override_problems.append(
                "registry override refused: production dispatch pins "
                f"{PINNED_REGISTRY_JSON}, overrides need the test flag the "
                "coordinator procedure never uses")
    if allow_test_overrides:
        registry_real = os.path.realpath(os.path.expanduser(registry_path))
        fixture = os.path.realpath(os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "fixture-registry.json"))
        temp_root = os.path.realpath(tempfile.gettempdir())
        if registry_real != fixture and os.path.commonpath(
                [registry_real, temp_root]) != temp_root:
            override_problems.append(
                "test override registry refused fail closed: behind the "
                "test flag the resolved registry must be fixture-registry.json "
                "beside the checker or under a temporary folder, "
                f"got: {registry_path} resolving to {registry_real}")
        lint_real = os.path.realpath(os.path.expanduser(lint_path))
        lint_parts = lint_real.split(os.sep)
        worktree_shape = (
            len(lint_parts) >= 3
            and re.fullmatch(r"lane\d+-worktree", lint_parts[-3]) is not None
            and lint_parts[-2] == "scripts"
            and lint_parts[-1] == "brief_lint.py")
        if not worktree_shape and os.path.commonpath(
                [lint_real, temp_root]) != temp_root:
            override_problems.append(
                "test override registry lint refused fail closed: behind "
                "the test flag the resolved lint must sit under a "
                "temporary folder or match the S1 worktree shape "
                "lane<number>-worktree/scripts/brief_lint.py, "
                f"got: {lint_path} resolving to {lint_real}")
    if override_problems:
        return s7_problems, override_problems, []
    registry_problems, registry_output = registry_slice(
        brief_path, lint_path, registry_path, timeout=timeout)
    registry_problems = (
        pair_problems(text, lint_path, registry_path, allow_test_overrides)
        + row_problems(text, registry_path)
        + registry_problems)
    return s7_problems, registry_problems, registry_output


EXPECTED_HASH_NAMES = ("brief", "plan", "registry", "registry_lint")


def expected_hash_problems(brief_path, lint_path, registry_path, expected):
    """Compare coordinator pass-hash record values with current bytes.

    Any expect value present requires all four together; a subset
    refuses naming the unsupplied flags, so partial verification
    never reads as a verified pass.
    """
    expected = expected or {}
    if not any(expected.get(name) for name in EXPECTED_HASH_NAMES):
        return []
    problems = []
    missing = [name for name in EXPECTED_HASH_NAMES if not expected.get(name)]
    if missing:
        flags = ", ".join(
            "--expect-" + name.replace("_", "-") + "-sha256" for name in missing)
        problems.append(
            "expected hash verification incomplete: all four pass-hash "
            f"record values are required together, unsupplied: {flags}, "
            "dispatch refuses, supply the full record or none")
    hashes = artefact_hashes(brief_path, lint_path, registry_path)
    for name in EXPECTED_HASH_NAMES:
        want = expected.get(name)
        if not want:
            continue
        got = hashes.get(name)
        if got != want.lower():
            problems.append(
                f"hash mismatch for {name}: pass-hash record {want.lower()} "
                f"but current bytes hash {got or 'unavailable'}, "
                "dispatch refuses, fresh lint and fresh record required")
    return problems


def _canonical_record_bytes(record):
    return json.dumps(
        record, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False).encode("utf-8")


def finalise_replay_record(record):
    """Return a copy carrying record_sha256 over every other field."""
    finalised = {key: value for key, value in record.items()
                 if key != "record_sha256"}
    finalised["record_sha256"] = hashlib.sha256(
        _canonical_record_bytes(finalised)).hexdigest()
    return finalised


def build_replay_record(brief_path, lint_path, registry_path, verdict):
    """Bind one lint verdict to the exact bytes checked.

    Hashes cover brief, plan, registry, registry checker, the plan
    slice beside this file and this dispatch checker itself. Missing
    artefacts hash as null, so a refusal record still names the gap
    through the verdict and the unavailable hash.
    """
    try:
        with open(brief_path, encoding="utf-8") as handle:
            text = handle.read()
    except (OSError, UnicodeDecodeError):
        text = ""
    hashes = artefact_hashes(brief_path, lint_path, registry_path)
    here = os.path.dirname(os.path.abspath(__file__))
    record = {
        "schema": "dispatch-replay-v1",
        "lane": (_field_values(text, "Lane") or [None])[0],
        "owner": (_field_values(text, "Owner") or [None])[0],
        "successor": (_field_values(text, "Successor") or [None])[0],
        "dispatch_stamp": (
            _field_values(text, "Dispatch stamp") or [None])[0],
        "verdict": verdict,
        "dispatch_proof_claimed": False,
        "hashes": {
            "brief": hashes["brief"],
            "plan": hashes["plan"],
            "registry": hashes["registry"],
            "registry_checker": hashes["registry_lint"],
            "plan_slice": sha256_of(
                os.path.join(here, "plan_brief_lint.py")),
            "dispatch_checker": sha256_of(os.path.abspath(__file__)),
        },
    }
    return finalise_replay_record(record)


_REPLAY_HASH_NAMES = ("brief", "plan", "registry", "registry_checker",
                      "plan_slice", "dispatch_checker")
_REPLAY_FIELDS = frozenset((
    "schema", "lane", "owner", "successor", "dispatch_stamp",
    "verdict", "dispatch_proof_claimed", "hashes", "record_sha256"))
_HEX64 = re.compile(r"[0-9a-f]{64}")


def _record_shape_problem(record):
    """Closed replay record shape, checked before any field is read."""
    if not isinstance(record, dict) or set(record) != _REPLAY_FIELDS:
        return "record fields are not the closed dispatch-replay-v1 set"
    if record["schema"] != "dispatch-replay-v1":
        return "record schema is not dispatch-replay-v1"
    if record["lane"] is not None and not (
            isinstance(record["lane"], str)
            and re.fullmatch(r"\d+", record["lane"])):
        return "record lane is not a lane number string or null"
    for field in ("owner", "successor", "dispatch_stamp"):
        if record[field] is not None and not isinstance(
                record[field], str):
            return f"record {field} is not a string or null"
    if record["verdict"] not in ("pass", "refuse"):
        return "record verdict is not pass or refuse"
    if record["dispatch_proof_claimed"] is not False:
        return "record dispatch_proof_claimed is not false"
    hashes = record["hashes"]
    if not isinstance(hashes, dict) or \
            set(hashes) != set(_REPLAY_HASH_NAMES):
        return "record hashes are not the closed six-hash record"
    for name, value in hashes.items():
        if value is not None and not (
                isinstance(value, str) and _HEX64.fullmatch(value)):
            return f"record hash {name} is not a sha256 value or null"
        if record["verdict"] == "pass" and value is None:
            return (f"record hash {name} is null on a pass verdict, "
                    "a pass record binds all six hashes")
    if not (isinstance(record["record_sha256"], str)
            and _HEX64.fullmatch(record["record_sha256"])):
        return "record record_sha256 is not a sha256 value"
    return None


def _no_duplicate_keys(pairs):
    record = {}
    for key, value in pairs:
        if key in record:
            raise ValueError(f"duplicate json key {key!r}")
        record[key] = value
    return record


def _parse_replay_content(content):
    """Parse replay bytes. Returns (records, problems).

    A file not ending in a newline is the torn-append shape and
    refuses whole: appending would concatenate onto the last line
    and destroy both records as evidence.
    """
    if not content:
        return [], []
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError as error:
        return [], [
            "replay record is not valid utf-8 text, malformed record "
            f"refuses and appends nothing: {error}"]
    if not text.endswith("\n"):
        return [], [
            "replay record file does not end in a newline, the "
            "torn-append shape refuses and appends nothing so the "
            "last record is never concatenated over"]
    records = []
    problems = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            problems.append(
                f"replay record line {number} is blank, malformed "
                "record refuses and appends nothing")
            continue
        try:
            record = json.loads(line, object_pairs_hook=_no_duplicate_keys)
        except ValueError as error:
            kind = ("duplicate json key" if "duplicate" in str(error)
                    else "malformed json")
            problems.append(
                f"replay record line {number} is {kind}, "
                "refuses and appends nothing")
            continue
        shape = _record_shape_problem(record)
        if shape or finalise_replay_record(record) != record:
            problems.append(
                f"replay record line {number} is malformed"
                + (f": {shape}" if shape else
                   " or its record hash does not recompute")
                + ", refuses and appends nothing")
            continue
        records.append(record)
    return records, problems


def _read_replay_records(path):
    if not os.path.exists(path):
        return [], []
    try:
        with open(path, "rb") as handle:
            content = handle.read()
    except OSError as error:
        return [], [f"replay record unreadable, appends nothing: {error}"]
    return _parse_replay_content(content)


def append_replay_record(path, record):
    """Append one record, idempotent on exact duplicate.

    Returns (status, problems) with status appended, duplicate or
    refused. Same lane and brief hash with any different binding is
    a replay mismatch and appends nothing. An exclusive lock is held
    across read, duplicate and mismatch check, and append, so two
    concurrent appends serialise instead of both passing the checks.
    The record is flushed to disk before success is reported.
    """
    if fcntl is None:
        return "refused", [
            "replay record append lock unavailable on this host, "
            "appends nothing rather than append unlocked"]
    record = finalise_replay_record(record)
    shape = _record_shape_problem(record)
    if shape:
        return "refused", [
            f"replay record to append is malformed: {shape}, "
            "appends nothing"]
    try:
        parent = os.path.dirname(os.path.abspath(path))
        os.makedirs(parent, exist_ok=True)
        handle = open(path, "a+b")
    except OSError as error:
        return "refused", [
            f"replay record could not be appended: {error}"]
    with handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            handle.seek(0)
            existing, problems = _parse_replay_content(handle.read())
            if problems:
                return "refused", problems
            for prior in existing:
                if prior == record:
                    return "duplicate", []
                if prior["lane"] == record["lane"] and \
                        prior["hashes"]["brief"] == \
                        record["hashes"]["brief"]:
                    return "refused", [
                        "replay mismatch: same lane and brief hash "
                        "already recorded with a different plan, "
                        "registry, checker, stamp or verdict binding, "
                        "appends nothing, fresh brief bytes and fresh "
                        "lint required"]
            handle.seek(0, os.SEEK_END)
            handle.write(_canonical_record_bytes(record))
            handle.write(b"\n")
            handle.flush()
            os.fsync(handle.fileno())
        except OSError as error:
            return "refused", [
                f"replay record could not be appended: {error}"]
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    return "appended", []


def verify_replay_record(path, brief_path, lint_path, registry_path,
                         verdict="pass"):
    """Refuse unless the exact current-byte record is already present."""
    existing, problems = _read_replay_records(path)
    if problems:
        return problems
    current = build_replay_record(
        brief_path, lint_path, registry_path, verdict)
    if current in existing:
        return []
    return [
        "replay mismatch: no record binds the current brief, plan, "
        "registry and checker bytes exactly, fresh lint and fresh "
        "replay record required"]


def _print_hashes(brief_path, lint_path, registry_path):
    hashes = artefact_hashes(brief_path, lint_path, registry_path)
    for name in ("brief", "plan", "registry", "registry_lint"):
        print(f"sha256 {name}: {hashes[name] or 'unavailable'}")
    return hashes


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("brief", help="BRIEF.md inside the lane plan folder")
    parser.add_argument("--registry-lint", default=PINNED_REGISTRY_LINT)
    parser.add_argument("--registry", default=PINNED_REGISTRY_JSON)
    parser.add_argument("--allow-test-overrides", action="store_true",
                        help="replay tests only, coordinator procedure never uses it")
    parser.add_argument("--replay-record", default=None,
                        help="append-only JSONL replay record to append")
    parser.add_argument("--verify-replay", default=None,
                        help="append-only JSONL replay record to verify")
    for name in ("brief", "plan", "registry", "registry-lint"):
        parser.add_argument(f"--expect-{name}-sha256", default=None,
                            help="pass-hash record value the lane verifies first")
    args = parser.parse_args(argv)
    if args.allow_test_overrides:
        print("TEST-ONLY: --allow-test-overrides given, a pass with this "
              "banner never dispatches a lane")
    if not os.path.isfile(args.brief):
        print(f"BRIEF INCOMPLETE\n- brief file does not exist: {args.brief}")
        _print_hashes(args.brief, args.registry_lint, args.registry)
        return 2
    s7_problems, registry_problems, registry_output = dispatch_lint(
        args.brief, args.registry_lint, args.registry,
        allow_test_overrides=args.allow_test_overrides)
    expected = {"brief": args.expect_brief_sha256, "plan": args.expect_plan_sha256,
                "registry": args.expect_registry_sha256,
                "registry_lint": args.expect_registry_lint_sha256}
    s7_problems = s7_problems + expected_hash_problems(
        args.brief, args.registry_lint, args.registry, expected)
    verdict = "refuse" if (s7_problems or registry_problems) else "pass"
    replay_problems = []
    replay_status = None
    if args.replay_record and args.verify_replay:
        replay_problems.append(
            "replay record and verify replay are separate runs, "
            "supply one at a time")
    elif args.verify_replay:
        replay_problems = verify_replay_record(
            args.verify_replay, args.brief, args.registry_lint,
            args.registry, verdict=verdict)
    elif args.replay_record:
        record = build_replay_record(
            args.brief, args.registry_lint, args.registry, verdict)
        replay_status, replay_problems = append_replay_record(
            args.replay_record, record)
    if s7_problems or registry_problems or replay_problems:
        print("BRIEF INCOMPLETE: coordinator does not dispatch this brief")
        for problem in s7_problems:
            print(f"- [S7 plan-first] {problem}")
        for problem in registry_problems:
            print(f"- [S1 registry] {problem}")
        for problem in replay_problems:
            print(f"- [replay] {problem}")
        if replay_status:
            print(f"replay record: {replay_status}, "
                  "dispatch proof not claimed")
        _print_hashes(args.brief, args.registry_lint, args.registry)
        return 2
    if replay_status:
        print(f"replay record: {replay_status}, "
              "dispatch proof not claimed")
    if args.verify_replay:
        print("replay record: verified exact bytes, "
              "dispatch proof not claimed")
    if args.allow_test_overrides:
        print("TEST PASS ONLY: replay pass behind the test banner, this "
              "never dispatches a lane and is not a brief complete verdict")
    else:
        print("BRIEF COMPLETE: brief bound to its lane plan, registry rows quoted "
              "exact or unknown verbatim named, artefact fields named, summary "
              "non-authoritative, Gstack fields are evidence pointers in real shapes")
        print("isolated checker: production caller absent, dispatch proof "
              "not claimed until coordinator wiring records this pass "
              "before a real spawn")
    for line in registry_output:
        if args.allow_test_overrides:
            line = re.sub(r"BRIEF[^A-Za-z0-9]+COMPLETE",
                          "[suppressed production pass phrase behind "
                          "test banner, never dispatches]", line,
                          flags=re.IGNORECASE)
        print(f"[S1 registry] {line}")
    _print_hashes(args.brief, args.registry_lint, args.registry)
    return 0


if __name__ == "__main__":
    sys.exit(main())
