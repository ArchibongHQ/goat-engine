#!/usr/bin/env python3
"""generate_checklist_template.py — generate the checklist template's
slip-build approved list FROM slips_config.json.

Usage:
  python3 generate_checklist_template.py [--config slips_config.json]
      [--template run_checklist.json] [--check] [--out <path>]

slips_config.json is the single source of truth for approved slips
(approved_slips, in config order). This script rewrites ONLY the
slip-build item of run_checklist.json (its title and verify text, naming
the approved display names and their count) and stamps the template with
a GENERATED marker. Every other item is preserved byte-for-byte in
meaning (the file is re-serialised, so key order inside untouched items
is preserved by construction — the script edits the loaded dict in
place and dumps it back).

Why this exists (F-257, 10 Dec 2026): the template hardcoded "10
categories" while slips_config.json approved 11 (xG 10, Peter-ordered
5 Dec 2026), so every board carrying xG 10 FAILed the blocking
slip-build item. A hand-edited count can never drift again: the count
and the names come from the config, and --check fails the run when a
stale template is found instead of letting it reach the 03:44 gate.

--check exits 0 when the template already matches the config, and 1
naming the disagreement when it does not (e.g. "template approves 10
slips, config approves 11: missing xG 10"). The pre-flight gate runs
--check; the pipeline never hand-edits the template.
"""
import argparse
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.join(HERE, "slips_config.json")
DEFAULT_TEMPLATE = os.path.join(HERE, "run_checklist.json")

GENERATED_MARKER = ("GENERATED - do not hand-edit. Run "
                    "generate_checklist_template.py to regenerate the "
                    "slip-build item from slips_config.json.")
GENERATED_FROM = "slips_config.json approved_slips"


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def approved_slips(config):
    """(normalized names, display names) in config order.

    Fails loudly when approved_slips names a category with no display
    name in categories[] — a generated list cannot name a slip it
    cannot display.
    """
    approved = config.get("approved_slips")
    if not isinstance(approved, list) or not approved:
        raise ValueError("slips_config.json has no non-empty approved_slips list")
    by_name = {}
    for cat in config.get("categories", []):
        if isinstance(cat, dict) and "name" in cat:
            by_name[cat["name"]] = cat.get("display") or cat["name"]
    missing = [n for n in approved if n not in by_name]
    if missing:
        raise ValueError(
            "slips_config.json approved_slips names categories with no "
            f"categories[] entry (no display name): {', '.join(missing)}")
    return list(approved), [by_name[n] for n in approved]


def slip_caps(config):
    """Approved display name -> max_legs, from categories[] (default 40)."""
    approved, displays = approved_slips(config)
    by_name = {c["name"]: c for c in config.get("categories", [])
               if isinstance(c, dict) and "name" in c}
    return {d: int(by_name[n].get("max_legs") or 40)
            for n, d in zip(approved, displays)}


def slip_build_item(display_names, caps=None):
    n = len(display_names)
    names = ", ".join(display_names)
    caps = caps or {}
    max_cap = max([caps.get(d, 40) for d in display_names] or [40])
    holders = [d for d in display_names if caps.get(d, 40) == max_cap]
    # Booking ceiling is 50 legs (run_checklist slip-build); a
    # category cap above it would raise the stated cap, never lower.
    cap = max(50, max_cap)
    if max_cap >= 50 and len(set(caps.get(d, 40)
                                 for d in display_names)) > 1:
        cap_text = (f"max {max_cap} legs each "
                    f"({', '.join(holders)}; others per config)")
    else:
        cap_text = f"max {cap} legs each"
    return {
        "blocking": True,
        "id": "slip-build",
        "rule": "Plan §14",
        "stage": "C. Slips & booking",
        "title": (f"Slip construction: {n} categories, {cap_text}, "
                  "one leg per match, clean floor -21.8 percent, "
                  "thin excluded from clean slips, overlap cap 3; "
                  "no Agree/Modify slips, no All-selections slip"),
        "verify": (f"slips.json: leg counts <={cap}, unique eventIds per slip, "
                   f"categories match the approved {n} ({names}), legs "
                   "ranked by the category rank key in slips_config.json, "
                   "short slips renamed to achieved odds or leg count, "
                   "no banned category names."),
    }


def diff_template(template, config):
    """Human-readable disagreements between template and config.

    Returns a list of fault strings (empty when they agree).
    """
    faults = []
    try:
        _, display_names = approved_slips(config)
    except ValueError as e:
        return [str(e)]
    want = slip_build_item(display_names, slip_caps(config))
    items = template.get("items", []) if isinstance(template, dict) else []
    got = next((i for i in items if i.get("id") == "slip-build"), None)
    if got is None:
        return ["run_checklist.json has no slip-build item"]
    if got.get("title") != want["title"]:
        faults.append(f"slip-build title disagrees with slips_config.json: "
                      f"template says {got.get('title')!r}, "
                      f"config implies {want['title']!r}")
    if got.get("verify") != want["verify"]:
        import re as _re
        m = _re.search(r"approved (\d+)", got.get("verify") or "")
        template_count = m.group(1) if m else "?"
        want_list = "(" + ", ".join(display_names) + ")"
        detail = ("template verify carries the approved list"
                  if want_list in (got.get("verify") or "")
                  else "template verify does not carry the approved list")
        faults.append(
            f"slip-build approved list disagrees with slips_config.json: "
            f"template approves {template_count} slips, config approves "
            f"{len(display_names)}; {detail}")
    return faults


def _replace_string_field(text, start, key, value):
    """Replace the JSON string value of `key` in `text` at/after `start`.

    Surgical text edit: only the value literal is replaced (re-escaped
    with json.dumps), so the rest of the file keeps its exact bytes —
    the template file is hand-edited history with mixed escaping and
    one off-indent item, and a full re-dump would reformat all of it.
    Returns the new text; raises ValueError if the field is not found.
    """
    import re as _re
    pat = _re.compile(r'"' + _re.escape(key) + r'"\s*:\s*"(?:[^"\\]|\\.)*"')
    m = pat.search(text, start)
    if not m:
        raise ValueError(f"field {key!r} not found in template after offset {start}")
    return text[:m.start()] + f'"{key}": {json.dumps(value, ensure_ascii=False)}' + text[m.end():]


def _upsert_top_level_keys(text):
    """Insert (or refresh) the _generated/_generated_from top-level keys.

    Placed after the "version" entry when present, else just before the
    final closing brace. Preserves every other byte.
    """
    import re as _re
    missing = []
    for key, value in (("_generated", GENERATED_MARKER),
                       ("_generated_from", GENERATED_FROM)):
        pat = _re.compile(r'"' + key + r'"\s*:\s*"(?:[^"\\]|\\.)*"')
        m = pat.search(text)
        if m:
            text = (text[:m.start()]
                    + f'"{key}": {json.dumps(value, ensure_ascii=False)}'
                    + text[m.end():])
        else:
            missing.append((key, value))
    if not missing:
        return text
    addition = ",\n  " + ",\n  ".join(
        f'"{k}": {json.dumps(v, ensure_ascii=False)}' for k, v in missing)
    m = _re.search(r'"version"\s*:\s*"(?:[^"\\]|\\.)*"', text)
    if m:
        return text[:m.end()] + addition + text[m.end():]
    idx = text.rstrip().rfind("}")
    head = text[:idx].rstrip()
    keys = ",\n  ".join(
        f'"{k}": {json.dumps(v, ensure_ascii=False)}' for k, v in missing)
    return head + ",\n  " + keys + "\n" + text[idx:]


def generate(config_path, template_path, out_path=None):
    config = load_json(config_path)
    template = load_json(template_path)
    _, display_names = approved_slips(config)
    want = slip_build_item(display_names, slip_caps(config))
    with open(template_path, encoding="utf-8") as f:
        text = f.read()
    items = template.get("items", [])
    if not any(i.get("id") == "slip-build" for i in items):
        raise ValueError("run_checklist.json has no slip-build item to update")
    anchor = text.find('"slip-build"')
    if anchor < 0:
        raise ValueError("run_checklist.json has no slip-build item to update")
    text = _replace_string_field(text, anchor, "title", want["title"])
    text = _replace_string_field(text, anchor, "verify", want["verify"])
    text = _upsert_top_level_keys(text)
    if not text.endswith("\n"):
        text += "\n"
    target = out_path or template_path
    with tempfile.NamedTemporaryFile("w", encoding="utf-8",
                                     dir=os.path.dirname(os.path.abspath(target)),
                                     prefix=".checklist-", delete=False) as tmp:
        tmp.write(text)
        tmp_path = tmp.name
    os.replace(tmp_path, target)
    return len(display_names), display_names


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", default=DEFAULT_CONFIG)
    p.add_argument("--template", default=DEFAULT_TEMPLATE)
    p.add_argument("--check", action="store_true",
                   help="fail naming any disagreement, change nothing")
    p.add_argument("--out", default=None,
                   help="write the regenerated template here instead of in place")
    args = p.parse_args(argv)
    try:
        config = load_json(args.config)
        template = load_json(args.template)
    except (OSError, ValueError) as e:
        print(f"generate_checklist_template: cannot read input: {e}", file=sys.stderr)
        return 2
    if args.check:
        faults = diff_template(template, config)
        if faults:
            print("generate_checklist_template: template is STALE vs "
                  "slips_config.json:", file=sys.stderr)
            for f in faults:
                print(f"  - {f}", file=sys.stderr)
            print("  Run generate_checklist_template.py (no --check) to "
                  "regenerate it; do not hand-edit the template.",
                  file=sys.stderr)
            return 1
        print("generate_checklist_template: template matches slips_config.json "
              f"({len(approved_slips(config)[1])} approved slips)")
        return 0
    try:
        n, names = generate(args.config, args.template, args.out)
    except (OSError, ValueError) as e:
        print(f"generate_checklist_template: {e}", file=sys.stderr)
        return 2
    print(f"generate_checklist_template: wrote slip-build for {n} approved "
          f"slips ({', '.join(names)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
