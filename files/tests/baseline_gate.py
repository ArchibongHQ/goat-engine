#!/usr/bin/env python3
"""Q104 baseline gate. Reads unittest FAIL/ERROR summary lines on stdin
or from a file argument, compares them with baseline.json beside this
script, and fails on any failure that is not a recorded known failure.
Known failures that now pass are reported so the baseline burns down."""
import json, sys
from pathlib import Path

def main(argv):
    here = Path(__file__).parent
    baseline = json.loads((here / "baseline.json").read_text())
    known = {e["test"] if isinstance(e, dict) else e for e in baseline["knownFailures"]}
    text = Path(argv[1]).read_text() if len(argv) > 1 else sys.stdin.read()
    current = {line.strip() for line in text.splitlines() if line.strip()}
    new = sorted(current - known)
    fixed = sorted(known - current)
    for f in fixed:
        print(f"baseline burn-down: now passing, remove from baseline.json: {f}")
    if new:
        print(f"baseline gate FAIL: {len(new)} new failure(s) not in baseline.json")
        for f in new:
            print(f"  new: {f}")
        return 1
    print(f"baseline gate ok: {len(current)} known failure(s), 0 new, baseline owner {baseline['owner']}, recorded {baseline['recorded']}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
