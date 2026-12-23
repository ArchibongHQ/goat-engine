#!/usr/bin/env python3
"""QA proof checks that sit beside qa_enforcement.py.

Each check answers one audit finding with a measured result, never an
estimate. Standard library only, so the checks run anywhere the suite
runs. Commands are added one finding at a time; see docs/qa-proof.md
for the plain words version of what each check proves and what it
does not prove.
"""
import argparse
import json
import os
import re
import sys
import tomllib
import types
from pathlib import Path

# QA-014: the suite runner strips rollout flags before discovery, so
# both flag modes run the same canonical suite. These labels say so.
# The environment values stay "off" and "on" for compatibility with
# qa.toml and the gate script; only the claim changed.
FLAG_MODE_LABELS = {
    "off": "canonical suite, rollout flags unset",
    "on": ("canonical suite, rollout flags exported then stripped "
           "by the runner (same suite, not distinct flag-on proof)"),
}

_PIN_HINTS = ("environ", "patch.dict", "setenv", "mock.patch",
              "patch.object", "os.environ[")


def flag_mode_label(mode):
    return FLAG_MODE_LABELS.get(mode, FLAG_MODE_LABELS["off"])


def configured_flags(root):
    """Flag names from qa.toml [flags], in file order."""
    path = Path(root) / "qa.toml"
    if not path.is_file():
        return []
    with path.open("rb") as fh:
        data = tomllib.load(fh)
    return list(data.get("flags", {}).get("names", []))


def flag_audit(root):
    """Per flag: test files that mention it and pinned references.

    A pinned reference is a mention on a line that also sets the
    environment (patch.dict, environ, setenv), which is how a test
    turns the flag on for itself after the runner stripped it. A flag
    with zero pinned references has no internally pinned flag-on test
    found by this scan; the scan is a line heuristic, so the report
    names it as a scan result, not as proof of absence.
    """
    root = Path(root)
    tests_dir = root / "files" / "tests"
    audit = {flag: {"test_files": 0, "refs": 0, "pinned_refs": 0,
                    "files": []}
             for flag in configured_flags(root)}
    if not audit or not tests_dir.is_dir():
        return audit
    for path in sorted(tests_dir.glob("test_*.py")):
        if re.match(r"test_qa0\d\d_", path.name):
            continue  # QA proof tests name flags to audit them
        try:
            lines = path.read_text(encoding="utf-8",
                                   errors="replace").splitlines()
        except OSError:
            continue
        seen = set()
        for index, line in enumerate(lines):
            for flag in audit:
                if flag not in line:
                    continue
                audit[flag]["refs"] += 1
                seen.add(flag)
                window = "\n".join(lines[max(0, index - 2):index + 1])
                if any(hint in window for hint in _PIN_HINTS):
                    audit[flag]["pinned_refs"] += 1
        for flag in seen:
            audit[flag]["test_files"] += 1
            audit[flag]["files"].append(path.name)
    return audit


def cmd_flag_audit(args):
    audit = flag_audit(args.root)
    print("Flag mode claim (QA-014): both modes run the "
          "same canonical suite.")
    print("  off: " + flag_mode_label("off"))
    print("  on:  " + flag_mode_label("on"))
    for flag, row in audit.items():
        print("%s: %d test file(s), %d reference(s), "
              "%d pinned reference(s)"
              % (flag, row["test_files"], row["refs"],
                 row["pinned_refs"]))
        if row["pinned_refs"] == 0:
            print("  WARNING: no internally pinned flag-on test "
                  "found by line scan for " + flag)
    if args.json:
        print(json.dumps(audit, indent=2, sort_keys=True))
    return 0


# QA-016: measured line coverage with the standard library only.
# Branch coverage is not measured by this tracer and every report
# says so. No floor is enforced unless a caller passes --fail-under
# with a number an owner chose; this tool only measures.

def _executable_lines(path):
    """Line numbers that carry bytecode, from the compiled module."""
    try:
        code = compile(Path(path).read_text(encoding="utf-8",
                                            errors="replace"),
                       str(path), "exec")
    except (OSError, SyntaxError):
        return set()
    lines = set()
    stack = [code]
    while stack:
        current = stack.pop()
        for _start, _end, line in current.co_lines():
            if line:
                lines.add(line)
        stack.extend(c for c in current.co_consts
                     if isinstance(c, types.CodeType))
    return lines


def _source_files(source_roots):
    """Map absolute path to report key for non-test Python files."""
    files = {}
    for root in source_roots:
        root = Path(root).resolve()
        candidates = [root] if root.is_file() else sorted(
            root.rglob("*.py"))
        for path in candidates:
            # Judge test and cache folders by their position inside
            # the named source root, never by the absolute prefix.
            # A source root that itself sits under a folder called
            # tests (the suite temp folder does) is still source the
            # caller named, while a tests folder inside the measured
            # tree stays excluded.
            relative = (Path(path.name) if root.is_file()
                        else path.relative_to(root))
            parts = set(relative.parts)
            if "__pycache__" in parts or "tests" in parts:
                continue
            if path.name.startswith("test_"):
                continue
            key = relative.as_posix()
            if key in files.values():
                key = root.name + "/" + key
            files[str(path)] = key
    return files


def measure_coverage(source_roots, run, scope_label=""):
    """Run callable under a line tracer; return measured report.

    Percent is executed executable lines divided by executable lines
    in the named source roots, times 100, rounded to two decimals.
    It is a measurement of this run and this scope only.
    """
    files = _source_files(source_roots)
    executable = {path: _executable_lines(path) for path in files}
    executed = {path: set() for path in files}
    wanted = set(files)
    resolved_cache = {}

    def canonical(filename):
        # Imports through a path with ".." segments report that
        # spelling in co_filename; resolve before matching, cached
        # because this runs on every line event.
        if filename in wanted:
            return filename
        if filename not in resolved_cache:
            real = os.path.realpath(filename)
            resolved_cache[filename] = real if real in wanted else None
        return resolved_cache[filename]

    monitoring = getattr(sys, "monitoring", None)
    if monitoring is not None:
        tool_id = None
        for candidate in range(2, 6):
            try:
                monitoring.use_tool_id(candidate, "qa_proof_coverage")
                tool_id = candidate
                break
            except ValueError:
                continue
        if tool_id is None:
            raise RuntimeError("no free sys.monitoring tool id")

        def on_line(code, line_number):
            filename = canonical(code.co_filename)
            if filename is not None:
                executed[filename].add(line_number)
            return None

        monitoring.register_callback(
            tool_id, monitoring.events.LINE, on_line)
        monitoring.set_events(tool_id, monitoring.events.LINE)
        try:
            run()
        finally:
            monitoring.set_events(tool_id, 0)
            monitoring.register_callback(
                tool_id, monitoring.events.LINE, None)
            monitoring.free_tool_id(tool_id)
    else:  # pragma: no cover, Python before 3.12
        def tracer(frame, event, arg):
            if event == "line":
                filename = canonical(frame.f_code.co_filename)
                if filename is not None:
                    executed[filename].add(frame.f_lineno)
            return tracer

        previous = sys.gettrace()
        sys.settrace(tracer)
        try:
            run()
        finally:
            sys.settrace(previous)

    rows = {}
    total_executable = 0
    total_executed = 0
    for path, key in sorted(files.items(), key=lambda item: item[1]):
        lines = executable[path]
        hit = lines & executed[path]
        total_executable += len(lines)
        total_executed += len(hit)
        rows[key] = {
            "executable": len(lines),
            "executed": len(hit),
            "percent": (round(100.0 * len(hit) / len(lines), 2)
                        if lines else 100.0),
            "missed_lines": sorted(lines - hit),
        }
    return {
        "scope": scope_label,
        "source_roots": [str(r) for r in source_roots],
        "branch": "not measured",
        "executable": total_executable,
        "executed": total_executed,
        "percent": (round(100.0 * total_executed / total_executable, 2)
                    if total_executable else 100.0),
        "files": rows,
    }


def cmd_coverage(args):
    import unittest
    if os.getcwd() not in sys.path:
        sys.path.insert(0, os.getcwd())
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for name in args.tests:
        suite.addTests(loader.loadTestsFromName(name))
    result_holder = {}

    def run():
        runner = unittest.TextTestRunner(verbosity=1)
        result_holder["result"] = runner.run(suite)

    report = measure_coverage(
        args.source, run,
        scope_label=args.scope or ("tests: " + ", ".join(args.tests)))
    result = result_holder["result"]
    report["tests_run"] = result.testsRun
    report["tests_failed"] = len(result.failures) + len(result.errors)
    report["tests_skipped"] = len(result.skipped)
    print("Coverage measured (QA-016), line coverage only; "
          "branch coverage is not measured by this tracer.")
    print("Scope: " + report["scope"])
    print("Source roots: " + ", ".join(report["source_roots"]))
    print("Tests run: %d, failed or errored: %d, skipped: %d"
          % (report["tests_run"], report["tests_failed"],
             report["tests_skipped"]))
    print("Lines: %d executed of %d executable = %.2f%%"
          % (report["executed"], report["executable"],
             report["percent"]))
    worst = sorted(report["files"].items(),
                   key=lambda item: item[1]["percent"])[:10]
    print("Lowest files in scope:")
    for key, row in worst:
        print("  %s: %.2f%% (%d/%d)" % (key, row["percent"],
                                        row["executed"],
                                        row["executable"]))
    if args.out:
        Path(args.out).write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
        print("Report written: " + args.out)
    if report["tests_failed"]:
        return 1
    if args.fail_under is not None and report["percent"] < args.fail_under:
        print("FAIL: measured %.2f%% is under the owner set floor "
              "%.2f%%" % (report["percent"], args.fail_under))
        return 1
    return 0

# QA-010: silent data gaps. A missing or zero value is a defect only
# when nothing names why. A named gap (provenance or gap reason beside
# the field) is reported as named, never hidden and never a failure
# of this detector. Product code decides what to do with a named gap;
# this check only refuses silence.

_GAP_FIELDS = ("expected_goals", "xg", "weather", "market_manifest",
               "rationale")


def _gap_reason(record, field):
    reasons = record.get("gap_reasons") or {}
    if isinstance(reasons, dict) and reasons.get(field):
        return str(reasons[field])
    for key in (field + "_gap_reason", field + "_provenance",
                field + "_source"):
        if record.get(key):
            return str(record[key])
    value = record.get(field)
    if isinstance(value, dict):
        for key in ("gap_reason", "provenance", "source"):
            if value.get(key):
                return str(value[key])
    return ""


def _is_gap_value(field, value):
    if isinstance(value, dict) and "value" in value:
        value = value["value"]
    if value is None or value == "" or value == [] or value == {}:
        return True
    if field in ("expected_goals", "xg"):
        return value == 0 or value == 0.0
    if field == "rationale":
        if isinstance(value, dict):
            return not str(value.get("text", "")).strip()
        return not isinstance(value, str) or not value.strip()
    return False


def detect_silent_gaps(record, prefix=""):
    """Return {'silent': [...], 'named': [...]} for one record.

    Records with a fixtures list are checked fixture by fixture.
    At least one expected goals spelling must be present or named;
    the other fields are checked when the record shape carries any
    of them, so a partial record cannot pass by omission of all.
    """
    silent, named = [], []
    if not isinstance(record, dict):
        return {"silent": [prefix + "record is not an object"],
                "named": []}
    fixtures = record.get("fixtures")
    if isinstance(fixtures, list) and fixtures:
        for index, fixture in enumerate(fixtures):
            sub = detect_silent_gaps(
                fixture, prefix + "fixtures[%d]." % index)
            silent.extend(sub["silent"])
            named.extend(sub["named"])
        return {"silent": silent, "named": named}
    fields = [f for f in _GAP_FIELDS if f in record]
    if not any(f in record for f in ("expected_goals", "xg")):
        fields.append("expected_goals")
    for field in ("weather", "market_manifest", "rationale"):
        if field not in fields:
            fields.append(field)
    for field in fields:
        if not _is_gap_value(field, record.get(field)):
            continue
        reason = _gap_reason(record, field)
        label = prefix + field
        if reason:
            named.append(label + ": " + reason)
        else:
            silent.append(label + " is missing or zero with no "
                          "provenance or gap reason named")
    return {"silent": silent, "named": named}


def _load_json_input(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def cmd_silent_gaps(args):
    data = _load_json_input(args.input)
    records = data if isinstance(data, list) else [data]
    silent, named = [], []
    for index, record in enumerate(records):
        result = detect_silent_gaps(record, "record[%d]." % index
                                     if len(records) > 1 else "")
        silent.extend(result["silent"])
        named.extend(result["named"])
    for item in named:
        print("NAMED GAP (QA-010): " + item)
    for item in silent:
        print("SILENT GAP (QA-010): " + item)
    print("QA-010: %d silent gap(s), %d named gap(s) in %s"
          % (len(silent), len(named), args.input))
    return 1 if silent else 0


# QA-011: delivery ledger duplicates. Restart safety means the same
# board for the same date and channel is delivered once, with a
# receipt. This check reads a ledger export; it sends nothing.

def check_delivery_ledger(entries):
    problems = []
    if not isinstance(entries, list):
        return ["ledger is not a list of entries"]
    delivered = {}
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            problems.append("entry[%d] is not an object" % index)
            continue
        status = str(entry.get("status", "")).lower()
        key = (str(entry.get("board_date") or entry.get("date") or ""),
               str(entry.get("channel") or ""),
               str(entry.get("idempotency_key") or
                   entry.get("board_id") or ""))
        if status in ("delivered", "sent"):
            if not key[0] or not key[1] or not key[2]:
                problems.append(
                    "entry[%d] delivered without board date, channel "
                    "and idempotency key or board id" % index)
            if not (entry.get("receipt_id") or
                    entry.get("message_id") or entry.get("receipt")):
                problems.append(
                    "entry[%d] delivered with no receipt or message "
                    "id recorded" % index)
            if key in delivered:
                problems.append(
                    "duplicate delivery for date %s channel %s key %s "
                    "(entries %d and %d): restart duplicate "
                    "suppression failed or the ledger double counts"
                    % (key[0], key[1], key[2], delivered[key], index))
            else:
                delivered[key] = index
        elif status not in ("pending", "failed", "withheld",
                            "queued", ""):
            problems.append("entry[%d] has unknown status %r"
                            % (index, entry.get("status")))
    return problems


def cmd_delivery_ledger(args):
    data = _load_json_input(args.input)
    entries = data.get("entries", data) if isinstance(data, dict) \
        else data
    problems = check_delivery_ledger(entries)
    for problem in problems:
        print("LEDGER PROBLEM (QA-011): " + problem)
    print("QA-011: %d problem(s) across %d ledger entr%s in %s"
          % (len(problems), len(entries) if isinstance(entries, list)
             else 0, "y" if isinstance(entries, list) and
             len(entries) == 1 else "ies", args.input))
    return 1 if problems else 0


# QA-012: proof environment preflight. Proof counts only on a named
# settled head, a clean tree, a known interpreter path, bounded load
# and bounded workers. This check reports; it runs no suite.

def proof_env_problems(head, expected_head, porcelain, load1,
                       load_cap, workers, python_path):
    problems = []
    if expected_head and head != expected_head:
        problems.append("head %s is not the named settled head %s; "
                        "proof on a moved head proves the wrong code"
                        % (head or "unknown", expected_head))
    dirty = [line for line in porcelain if line.strip()]
    if dirty:
        problems.append("working tree is dirty (%d path(s), first: "
                        "%s); name and exclude them by a recorded "
                        "rule or clean the tree before proof"
                        % (len(dirty), dirty[0].strip()))
    if load_cap is not None and load1 is not None and \
            load1 > load_cap:
        problems.append("load average %.2f is over the cap %.2f; "
                        "heavy proof waits" % (load1, load_cap))
    if workers is not None and workers > 2:
        problems.append("workers %d exceeds the cap of 2" % workers)
    if not python_path:
        problems.append("python3 was not found on PATH; shell path "
                        "faults must fail here, not mid suite")
    return problems


def cmd_proof_env(args):
    import shutil
    import subprocess
    root = Path(args.root)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root,
                          capture_output=True, text=True)
    status = subprocess.run(["git", "status", "--porcelain"],
                            cwd=root, capture_output=True, text=True)
    try:
        load1 = os.getloadavg()[0]
    except OSError:
        load1 = None
    problems = proof_env_problems(
        head.stdout.strip(), args.expected_head,
        status.stdout.splitlines(), load1, args.load_cap,
        args.workers, shutil.which("python3") or "")
    print("QA-012 proof environment: head %s, load %s, workers %s"
          % (head.stdout.strip()[:12] or "unknown",
             "%.2f" % load1 if load1 is not None else "unknown",
             args.workers))
    for problem in problems:
        print("PROOF ENV PROBLEM (QA-012): " + problem)
    print("QA-012: %d problem(s)" % len(problems))
    return 1 if problems else 0


# QA-013: repo and live drift. Compare two trees by content hash so
# calibration or shadow files that exist on one side only, or differ,
# are named instead of assumed away.

def _tree_hashes(root):
    import hashlib
    root = Path(root)
    hashes = {}
    if not root.is_dir():
        return hashes
    for path in sorted(root.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        digest = hashlib.sha256()
        try:
            digest.update(path.read_bytes())
        except OSError:
            continue
        hashes[path.relative_to(root).as_posix()] = digest.hexdigest()
    return hashes


def compare_trees(repo_dir, live_dir):
    repo, live = _tree_hashes(repo_dir), _tree_hashes(live_dir)
    return {
        "only_repo": sorted(set(repo) - set(live)),
        "only_live": sorted(set(live) - set(repo)),
        "differ": sorted(k for k in set(repo) & set(live)
                         if repo[k] != live[k]),
        "repo_files": len(repo),
        "live_files": len(live),
    }


def cmd_drift(args):
    result = compare_trees(args.repo, args.live)
    print("QA-013 drift: repo %d file(s) at %s, live %d file(s) at %s"
          % (result["repo_files"], args.repo,
             result["live_files"], args.live))
    total = 0
    for label in ("only_repo", "only_live", "differ"):
        total += len(result[label])
        for name in result[label][:args.limit]:
            print("  %s: %s" % (label, name))
        if len(result[label]) > args.limit:
            print("  %s: and %d more (raise --limit to list all)"
                  % (label, len(result[label]) - args.limit))
    print("QA-013: %d drifted path(s)" % total)
    return 1 if total else 0

# QA-015: skipped tests need a register row each. The scan finds
# static skip sites; the nightly skipped count is a runtime count and
# the two numbers are different things, so reports name which one
# they quote. Owner and expiry are never invented by this tool: a
# row that says UNKNOWN is an open item, and --strict fails on it.

_SKIP_PY = re.compile(
    r"^\s*@.*\bskip(?:Unless|If)?\b|raise\s+unittest\.SkipTest|"
    r"self\.skipTest\(")
_SKIP_JS = re.compile(r"\b(?:test|it|describe)\.skip\(")
_STRING = re.compile(r'"([^"]{3,})"|\'([^\']{3,})\'')
_SKIP_HINT = ("not present", "missing", "absent", "skip", "slow",
              "e2e", "requires", "only", "disabled", "not on path",
              "not available", "unavailable", "scope", "layout",
              "fixture", "register", "evidence", "folder",
              "vm-only", "audit table", "live ")


def _skip_reason(lines, index):
    window = " ".join(lines[index:index + 4])
    for match in _STRING.finditer(window):
        text = (match.group(1) or match.group(2) or "").strip()
        if any(hint in text.lower() for hint in _SKIP_HINT):
            return text
    return ""


def scan_skip_sites(root):
    root = Path(root)
    sites = []
    py_files = sorted((root / "files" / "tests").glob("test_*.py"))
    js_files = []
    app = root / "app"
    if app.is_dir():
        js_files = [p for p in sorted(app.rglob("*.mjs"))
                    if "node_modules" not in p.parts
                    and ("test" in p.name or "spec" in p.name)]
    for path, pattern in [(p, _SKIP_PY) for p in py_files] + \
            [(p, _SKIP_JS) for p in js_files]:
        try:
            lines = path.read_text(encoding="utf-8",
                                   errors="replace").splitlines()
        except OSError:
            continue
        for index, line in enumerate(lines):
            if pattern.search(line):
                sites.append({
                    "path": path.relative_to(root).as_posix(),
                    "line": index + 1,
                    "reason": _skip_reason(lines, index),
                })
    return sites


def check_skip_register(sites, register_text):
    missing, unknown = [], 0
    for site in sites:
        marker = "%s:%d" % (site["path"], site["line"])
        if marker not in register_text:
            missing.append(marker)
    for line in register_text.splitlines():
        if line.startswith("|") and "UNKNOWN" in line:
            unknown += 1
    return {"sites": len(sites), "missing_rows": missing,
            "unknown_owner_or_expiry_rows": unknown}


def cmd_skip_audit(args):
    sites = scan_skip_sites(args.root)
    register = Path(args.root) / args.register
    text = register.read_text(encoding="utf-8") \
        if register.is_file() else ""
    result = check_skip_register(sites, text)
    print("QA-015 static skip sites scanned: %d (runtime skipped "
          "count per suite run is a different number)"
          % result["sites"])
    for marker in result["missing_rows"]:
        print("SKIP WITHOUT REGISTER ROW (QA-015): " + marker)
    print("QA-015 register rows with UNKNOWN owner or expiry: %d"
          % result["unknown_owner_or_expiry_rows"])
    if result["missing_rows"]:
        return 1
    if args.strict and result["unknown_owner_or_expiry_rows"]:
        print("FAIL (QA-015 strict): owner and expiry must be named "
              "by a person, never invented by this tool")
        return 1
    return 0


# QA-017: flaky rate is measured from recorded per test outcomes or
# it is unknown. A test that both passes and fails on the same head
# is flaky by definition here. Rerun until green without recording
# both outcomes destroys the evidence this check needs.

def analyse_flakes(outcomes):
    by_test = {}
    for row in outcomes:
        if not isinstance(row, dict) or not row.get("test"):
            continue
        key = (str(row["test"]), str(row.get("head", "")))
        by_test.setdefault(key, set()).add(
            str(row.get("outcome", "")).lower())
    flaky = sorted(test for (test, _head), seen in by_test.items()
                   if "pass" in seen and "fail" in seen)
    distinct = len({test for test, _head in by_test})
    return {
        "outcomes": len(outcomes),
        "distinct_tests": distinct,
        "flaky_tests": flaky,
        "flaky_rate_percent": (
            round(100.0 * len(flaky) / distinct, 2)
            if distinct else None),
    }


def check_flake_register(text, today):
    """today is an ISO date string; rows are markdown table rows."""
    problems = []
    for line in text.splitlines():
        if not line.startswith("|") or "---" in line:
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if not cells or cells[0] in ("Test", ""):
            continue
        if any("UNKNOWN" in cell for cell in cells):
            problems.append("quarantine row with UNKNOWN owner or "
                            "expiry: " + cells[0])
        for cell in cells:
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", cell) and \
                    cell < today:
                problems.append("quarantine expired %s for %s; "
                                "renew with a named owner or remove "
                                "the quarantine" % (cell, cells[0]))
    return problems


def cmd_flake_analyse(args):
    raw = Path(args.input).read_text(encoding="utf-8").strip()
    if not raw:
        outcomes = []
    elif raw.startswith("["):
        outcomes = json.loads(raw)
    else:
        outcomes = [json.loads(line) for line in raw.splitlines()
                    if line.strip()]
    result = analyse_flakes(outcomes)
    if result["flaky_rate_percent"] is None:
        print("QA-017 flaky rate: unknown. No recorded per test "
              "outcomes in %s, so no rate is quoted." % args.input)
    else:
        print("QA-017 flaky rate measured: %.2f%% (%d flaky of %d "
              "distinct tests, %d outcomes) in %s"
              % (result["flaky_rate_percent"],
                 len(result["flaky_tests"]),
                 result["distinct_tests"], result["outcomes"],
                 args.input))
        for test in result["flaky_tests"]:
            print("  FLAKY (pass and fail on same head): " + test)
    return 0

# QA-019 and QA-020: input and browser matrices. A matrix row may
# say Proven only with an evidence path that exists in the repo.
# Anything else must say Not proven or Blocked in plain words, so a
# designed matrix can never be quoted as executed proof.

_MATRIX_STATUSES = ("Not proven", "Proven", "Blocked")


def validate_matrix(text, required_terms, root):
    problems = []
    lowered = text.lower()
    for term in required_terms:
        if term.lower() not in lowered:
            problems.append("matrix is missing required coverage: "
                            + term)
    for line in text.splitlines():
        if not line.startswith("|") or "---" in line:
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if not cells or cells[0] in ("Field", "Surface", ""):
            continue
        statuses = [s for s in _MATRIX_STATUSES
                    if any(s == cell for cell in cells)]
        if not statuses:
            problems.append("matrix row has no plain status "
                            "(Not proven, Proven, or Blocked): "
                            + cells[0])
        if "Proven" in statuses:
            evidence = re.findall(r"`([^`]+)`", line)
            if not evidence or not any(
                    (Path(root) / item).exists() for item in evidence):
                problems.append(
                    "matrix row claims Proven with no existing "
                    "evidence path in backticks: " + cells[0])
    return problems


def cmd_matrix_check(args):
    text = Path(args.input).read_text(encoding="utf-8")
    problems = validate_matrix(text, args.require or [], args.root)
    for problem in problems:
        print("MATRIX PROBLEM: " + problem)
    print("Matrix check %s: %d problem(s)"
          % (args.input, len(problems)))
    return 1 if problems else 0


def build_parser():
    parser = argparse.ArgumentParser(
        prog="qa_proof.py",
        description="Measured QA proof checks, one per audit finding.")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("flag-audit",
                       help="QA-014 honest flag claim and pinned tests")
    p.add_argument("--root", default=".")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_flag_audit)
    p = sub.add_parser("coverage",
                       help="QA-016 measured line coverage report")
    p.add_argument("--source", action="append", required=True,
                   help="source root to measure (repeatable)")
    p.add_argument("--tests", nargs="+", required=True,
                   help="unittest module names to run under the tracer")
    p.add_argument("--scope", default="",
                   help="plain words scope label for the report")
    p.add_argument("--out", help="write the JSON report to this path")
    p.add_argument("--fail-under", type=float, default=None,
                   help="owner chosen floor percent; unset means "
                        "measure only, enforce nothing")
    p.set_defaults(func=cmd_coverage)
    p = sub.add_parser("silent-gaps",
                       help="QA-010 silent data gap detector")
    p.add_argument("--input", required=True,
                   help="JSON record, list, or board with fixtures")
    p.set_defaults(func=cmd_silent_gaps)
    p = sub.add_parser("delivery-ledger",
                       help="QA-011 duplicate delivery check")
    p.add_argument("--input", required=True,
                   help="JSON ledger list or object with entries")
    p.set_defaults(func=cmd_delivery_ledger)
    p = sub.add_parser("proof-env",
                       help="QA-012 proof environment preflight")
    p.add_argument("--root", default=".")
    p.add_argument("--expected-head", default="")
    p.add_argument("--load-cap", type=float, default=8.0)
    p.add_argument("--workers", type=int, default=2)
    p.set_defaults(func=cmd_proof_env)
    p = sub.add_parser("drift",
                       help="QA-013 repo and live tree drift")
    p.add_argument("--repo", required=True)
    p.add_argument("--live", required=True)
    p.add_argument("--limit", type=int, default=50)
    p.set_defaults(func=cmd_drift)
    p = sub.add_parser("skip-audit",
                       help="QA-015 skip register completeness")
    p.add_argument("--root", default=".")
    p.add_argument("--register", default="docs/qa-skip-register.md")
    p.add_argument("--strict", action="store_true",
                   help="fail while any owner or expiry is UNKNOWN")
    p.set_defaults(func=cmd_skip_audit)
    p = sub.add_parser("flake-analyse",
                       help="QA-017 measured flaky rate")
    p.add_argument("--input", required=True,
                   help="JSON list or JSON lines of test outcomes")
    p.set_defaults(func=cmd_flake_analyse)
    p = sub.add_parser("matrix-check",
                       help="QA-019 QA-020 matrix honesty check")
    p.add_argument("--input", required=True)
    p.add_argument("--root", default=".")
    p.add_argument("--require", action="append",
                   help="required coverage term (repeatable)")
    p.set_defaults(func=cmd_matrix_check)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
