#!/usr/bin/env python3
"""Generate docs tables from code/config (Batch H1, 11 Dec 2026).

Hand-maintained family/slip counts in the plan docs went stale three
times (16/17/18/19/20 families, 22 slip categories). Single source of
truth instead: the family register is parsed from goat_merge.py
(WHITELIST_FAMILIES + CUT_FAMILIES, ast only, never imported) and the
slip table from slips_config.json. Output: docs/generated-tables.md.

Leading-digit odds bands (decided 11 Dec 2026: a "3 odds" slip may land
anywhere in [3,4), likewise 100/1000/20000) are not yet fields in
slips_config.json -- the config still carries the older target/ceiling
pairs. The generator prints the decided bands from LEADING_DIGIT_BANDS
below and flags the config migration as pending; when the config gains
band fields, read them from there and delete the constant. Regenerate
after batches A-D land: counts here reflect the branch base they were
generated from (stamped in the output).

Usage: python3 generate_docs_tables.py [--out docs/generated-tables.md]
       [--check]   exit 1 if the committed file differs from generated
"""
import argparse
import ast
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

# Decided 11 Dec 2026 (leading-digit bands). Config migration pending.
LEADING_DIGIT_BANDS = {
    "three_odds": (3, 4),
    "hundred_odds": (100, 200),
    "thousand_odds": (1000, 2000),
    "twenty_thousand_odds": (20000, 30000),
}


def family_register(path=None):
    path = Path(path) if path else HERE / "goat_merge.py"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name):
            continue
        if target.id not in ("WHITELIST_FAMILIES", "CUT_FAMILIES"):
            continue
        found[target.id] = set(ast.literal_eval(node.value.args[0]))
    if set(found) != {"WHITELIST_FAMILIES", "CUT_FAMILIES"}:
        raise ValueError("family register not found in %s" % path)
    return found["WHITELIST_FAMILIES"], found["CUT_FAMILIES"]


def slip_categories(path=None):
    path = Path(path) if path else HERE / "slips_config.json"
    config = json.loads(path.read_text(encoding="utf-8"))
    return config


def render(today=None):
    whitelist, cut = family_register()
    config = slip_categories()
    cats = config["categories"]
    approved = config["approved_slips"]
    wat = timezone(timedelta(hours=1))
    stamp = today or datetime.now(wat).strftime("%Y-%m-%d")
    lines = [
        "# Generated tables — families and slips",
        "",
        "Generated %s WAT by `files/generate_docs_tables.py` from "
        "`files/goat_merge.py` and `files/slips_config.json`. "
        "Do not hand-edit; regenerate instead. Counts reflect the "
        "branch base at generation time — regenerate after parallel "
        "batches land." % stamp,
        "",
        "## Family register (%d keys: %d whitelist + %d cut)" % (
            len(whitelist) + len(cut), len(whitelist), len(cut)),
        "",
        "| Family key | Status |",
        "|---|---|",
    ]
    for key in sorted(whitelist):
        lines.append("| `%s` | whitelist |" % key)
    for key in sorted(cut):
        lines.append("| `%s` | cut (recorded, never selected) |" % key)
    lines += [
        "",
        "## Slip categories (%d approved)" % len(approved),
        "",
        "| Slip | Display | Max legs | Rank key | Odds band |",
        "|---|---|---|---|---|",
    ]
    by_name = {c["name"]: c for c in cats}
    for name in approved:
        cat = by_name[name]
        band = LEADING_DIGIT_BANDS.get(name)
        band_s = "[%g, %g)" % band if band else "—"
        lines.append("| `%s` | %s | %s | `%s` | %s |" % (
            name, cat.get("display", name), cat.get("max_legs", "—"),
            cat.get("rank_key", "—"), band_s))
    lines += [
        "",
        "Odds bands are the leading-digit bands decided 11 Dec 2026 "
        "(`3 odds` = [3, 4), `100 odds` = [100, 200), `1000 odds` = "
        "[1000, 2000), `20,000 odds` = [20000, 30000)). "
        "`slips_config.json` still carries the older target/ceiling "
        "pairs; migrating the config to band fields is pending, and "
        "this table must be regenerated when it lands.",
        "",
    ]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=str(ROOT / "docs/generated-tables.md"))
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    text = render()
    if args.check:
        current = Path(args.out).read_text(encoding="utf-8") \
            if Path(args.out).exists() else ""
        # The date stamp alone must not fail the check.
        strip = lambda s: [l for l in s.splitlines()
                           if not l.startswith("Generated ")]
        if strip(current) != strip(text):
            print("STALE: %s differs from generated tables" % args.out)
            return 1
        print("OK: %s matches code/config" % args.out)
        return 0
    Path(args.out).write_text(text, encoding="utf-8")
    print("wrote %s" % args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
