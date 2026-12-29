"""Select test modules affected by changed paths.

Purpose: draft pull requests run only affected tests; ready and
merge-group runs always run the full sharded suite. Selection is
conservative: an unmapped production change selects every module
(fail towards coverage, never towards skipping). Documentation-only
changes select nothing. Inputs are changed file paths; output is a
sorted list of test module names without the .py suffix.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DOC_SUFFIXES = (".md", ".txt", ".rst")
DOC_PREFIXES = ("docs/",)


def all_modules():
    """Every discoverable test module in this directory."""
    return sorted(
        name[:-3] for name in os.listdir(HERE)
        if name.startswith("test_") and name.endswith(".py"))


def select(changed):
    """Map changed paths to affected test modules, conservatively."""
    modules = all_modules()
    selected = set()
    for path in changed:
        path = path.strip().replace("\\", "/")
        if not path:
            continue
        if path.endswith(DOC_SUFFIXES) or path.startswith(DOC_PREFIXES):
            continue
        base = os.path.basename(path)
        if base.startswith("test_") and base.endswith(".py"):
            selected.add(base[:-3])
            continue
        stem = base[:-3] if base.endswith(".py") else base
        hits = [m for m in modules if stem and stem in m]
        if hits:
            selected.update(hits)
        else:
            # Unmapped production change: run everything.
            return modules
    return sorted(selected)


def main(argv):
    """Print selected modules, one per line; paths from argv/stdin."""
    changed = argv[1:] or sys.stdin.read().splitlines()
    for module in select(changed):
        print(module)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
