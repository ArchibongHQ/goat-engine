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
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
