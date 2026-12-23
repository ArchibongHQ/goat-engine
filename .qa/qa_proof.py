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
            parts = set(path.parts)
            if "__pycache__" in parts or "tests" in parts:
                continue
            if path.name.startswith("test_"):
                continue
            key = (path.name if root.is_file()
                   else path.relative_to(root).as_posix())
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
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
