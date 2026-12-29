"""Pre-push affected-test selector and runner.

Purpose: keep red code from reaching CI by running only the targeted
tests for the files being pushed. This is not the exact suite and
never replaces it; the exact suite stays the merge gate in CI or the
serial slot. Docs-only pushes take a fast path. Code changes with no
mapped test fail closed by name. Load above the ceiling refuses to
start tests, matching the suite rule, so a push never stacks work on
an overloaded box.
"""
import os
import re
import subprocess
import sys

LOAD_CEILING = 8.0
DOC_SUFFIXES = (".md", ".txt", ".rst")
CODE_SUFFIXES = (".py", ".js", ".mjs", ".cjs", ".sh", ".yml", ".yaml", ".json")


def is_docs_only(paths):
    """True when every changed path is documentation."""
    return bool(paths) and all(
        p.startswith("docs/") or p.endswith(DOC_SUFFIXES) for p in paths)


def load_average():
    """One-minute load average, or None where unavailable."""
    try:
        return os.getloadavg()[0]
    except (AttributeError, OSError):
        return None


def map_python_tests(paths, test_files):
    """Map changed Python paths to test module names.

    A changed test file maps to itself. A changed module maps to test
    files whose name contains the module stem. Returns (modules,
    unmapped_code_paths).
    """
    modules, unmapped = set(), []
    for path in paths:
        if not path.endswith(".py"):
            continue
        stem = os.path.splitext(os.path.basename(path))[0]
        if "/tests/" in path or path.startswith("files/tests/"):
            if stem.startswith("test_"):
                modules.add(stem)
            continue
        hits = [t for t in test_files if stem in t]
        if hits:
            modules.update(os.path.splitext(os.path.basename(h))[0] for h in hits)
        else:
            unmapped.append(path)
    return sorted(modules), unmapped


def map_js_tests(paths, js_test_files):
    """Map changed JS paths to node test files by stem, like Python."""
    tests, unmapped = set(), []
    for path in paths:
        if not path.endswith((".js", ".mjs", ".cjs")):
            continue
        if ".test." in path:
            tests.add(path)
            continue
        stem = os.path.splitext(os.path.basename(path))[0]
        hits = [t for t in js_test_files if stem in os.path.basename(t)]
        if hits:
            tests.update(hits)
        else:
            unmapped.append(path)
    return sorted(tests), unmapped


def changed_files(base, head="HEAD"):
    """Changed paths between base and head; raises on git failure."""
    out = subprocess.run(
        ["git", "diff", "--name-only", f"{base}...{head}"],
        capture_output=True, text=True, check=True)
    return [line.strip() for line in out.stdout.splitlines() if line.strip()]


def list_files(pattern_args):
    out = subprocess.run(["git", "ls-files"] + pattern_args,
                         capture_output=True, text=True, check=True)
    return [line.strip() for line in out.stdout.splitlines() if line.strip()]


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if os.environ.get("GOAT_PREPUSH_SKIP") == "1":
        print("pre-push: GOAT_PREPUSH_SKIP=1, skipping by operator override")
        return 0
    base = argv[0] if argv else "origin/main"
    try:
        paths = changed_files(base)
    except subprocess.CalledProcessError:
        print(f"pre-push: FAIL base ref does not resolve: {base}")
        return 2
    if not paths:
        print("pre-push: no changed files, nothing to test")
        return 0
    if is_docs_only(paths):
        print(f"pre-push: docs-only ({len(paths)} files), fast path")
        return 0
    code = [p for p in paths if p.endswith(CODE_SUFFIXES)]
    py_tests = list_files(["files/tests/test_*.py"])
    js_tests = [p for p in list_files(["app/*.test.*"]) if ".test." in p]
    modules, unmapped_py = map_python_tests(paths, py_tests)
    js, unmapped_js = map_js_tests(paths, js_tests)
    unmapped = unmapped_py + unmapped_js
    if unmapped:
        print("pre-push: FAIL code change with no mapped targeted test:")
        for path in unmapped:
            print(f"  {path}")
        print("Add a targeted test, or push with GOAT_PREPUSH_SKIP=1 "
              "and name why in the pull request.")
        return 2
    if code and not modules and not js:
        print("pre-push: FAIL code change mapped to no tests")
        return 2
    load = load_average()
    if load is not None and load > LOAD_CEILING:
        print(f"pre-push: load {load:.2f} above ceiling {LOAD_CEILING:.0f}; "
              "refusing to start tests, retry when the box settles")
        return 2
    if modules:
        print(f"pre-push: running {len(modules)} targeted python modules")
        result = subprocess.run(
            [sys.executable, "-m", "unittest"] + modules,
            cwd="files/tests")
        if result.returncode != 0:
            print("pre-push: FAIL targeted python tests")
            return result.returncode
    if js:
        print(f"pre-push: running {len(js)} targeted node tests")
        result = subprocess.run(["node", "--test"] + js)
        if result.returncode != 0:
            print("pre-push: FAIL targeted node tests")
            return result.returncode
    print("pre-push: targeted tests pass (exact suite remains the merge gate)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
