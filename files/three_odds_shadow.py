#!/usr/bin/env python3
"""Compatibility shim. The live module is three_odds_enhanced.

Old imports and old cron bodies that still name three_odds_shadow
keep working. New code imports three_odds_enhanced. The enhanced
slip is live and booked; nothing here is shadow.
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
