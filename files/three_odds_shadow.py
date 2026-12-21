#!/usr/bin/env python3
"""Compatibility shim. The live module is three_odds_enhanced.

Old imports and old cron bodies that still name three_odds_shadow
keep working. New code imports three_odds_enhanced. The enhanced
slip is live and booked; nothing here is shadow.

Archive test record, checked 21 Dec 2026: the archive at
GOAT-ENGINE-UPDATED-2026-12-20 carries
files/tests/test_three_odds_shadow.py, which is absent under that
name on the current main branch. It is not restored as a second
copy because the newer files/tests/test_three_odds_enhanced.py
supersedes it. The evidence is a line by line comparison of the
archive test against the current test: the only differences are
the import name, three_odds_shadow in the archive against
three_odds_enhanced now, and the test class name. Every test
method, fixture leg and assertion is otherwise identical, and
this shim re-exports the same functions the archive test called,
which files/tests/test_no_shadow_labels.py pins by identity.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from three_odds_enhanced import *  # noqa: F401,F403
from three_odds_enhanced import write_report  # noqa: F401

if __name__ == "__main__":
    import argparse
    import json
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--date", default=None)
    args = ap.parse_args()
    print(json.dumps(write_report(args.run_dir)))
