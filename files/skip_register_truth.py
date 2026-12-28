#!/usr/bin/env python3
"""Mechanical skip-register truth check (QA-015, position 20 strict).

Keeps docs/qa-skip-register.md and the code from drifting apart in both
directions:

- every static skip site in code has exactly one register row;
- every register row names a real skip site at the same path and line;
- every row has a named owner, a valid expiry inside the adopted ninety
  day window, and a named unskip condition;
- every unskip condition is grounded in the site's own code window, so a
  row cannot claim a condition the code does not carry.

The scan is a line heuristic, same shape as .qa/qa_proof.py, and is
reported as a scan result, not proof of absence. The check opens no
network, changes no file, and invents no owner, expiry, or condition.
"""
import argparse
import json
import re
import sys
import unicodedata
from datetime import date, timedelta
from pathlib import Path

REGISTER_REL = "docs/qa-skip-register.md"
MAX_EXPIRY_DAYS = 90
COLUMNS = 5
_SKIP_PY = re.compile(
    r"^\s*@.*\bskip(?:Unless|If)?\b|raise\s+unittest\.SkipTest|"
    r"self\.skipTest\(")
_SKIP_JS = re.compile(r"\b(?:test|it|describe)\.skip\(")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_PLACEHOLDER_WORDS = {
    "unknown", "tbd", "n/a", "na", "none", "null", "unset", "pending",
    "unassigned", "to be named", "to be decided",
}
_STOPWORDS = {
    "the", "and", "for", "are", "but", "not", "you", "all", "any",
    "can", "had", "her", "was", "one", "our", "out", "has", "have",
    "this", "that", "with", "from", "into", "when", "then", "than",
    "they", "them", "their", "there", "here", "will", "would", "could",
    "should", "been", "being", "does", "did", "doing", "only", "also",
    "so", "its", "it", "is", "are", "was", "were", "be", "been",
    "instead", "skipping", "skip", "check", "checks", "test", "tests",
    "runs", "run", "named", "present", "available", "instead",
}


def _canonical(value):
    if not isinstance(value, str):
        return ""
    kept = "".join(
        char for char in unicodedata.normalize("NFKD", value)
        if unicodedata.category(char) != "Cf"
        and not unicodedata.category(char).startswith("M"))
    return " ".join(kept.casefold().split()).strip(
        " .()[]{}<>\"'`*_#-:;,|/\\")


def _is_placeholder(value):
    canon = _canonical(value)
    if not canon:
        return True
    if canon in _PLACEHOLDER_WORDS:
        return True
    words = re.findall(r"[a-z0-9]+", canon)
    if words and words[0] in _PLACEHOLDER_WORDS:
        return True
    compact = re.sub(r"[^a-z0-9]+", "", canon)
    return any(compact == re.sub(r"[^a-z0-9]+", "", word)
               for word in _PLACEHOLDER_WORDS)


def _tokens(text):
    words = re.findall(r"[a-z0-9_]{3,}", (text or "").lower())
    return {word for word in words
            if word not in _STOPWORDS and not word.isdigit()}


def scan_skip_sites(root):
    """Return static skip sites under files/tests and app test files."""
    root = Path(root)
    sites = []
    py_files = sorted((root / "files" / "tests").glob("test_*.py"))
    js_files = []
    app = root / "app"
    if app.is_dir():
        js_files = [
            path for path in sorted(app.rglob("*.mjs"))
            if "node_modules" not in path.parts
            and ("test" in path.name or "spec" in path.name)]
    for path, pattern in [(item, _SKIP_PY) for item in py_files] + \
            [(item, _SKIP_JS) for item in js_files]:
        try:
            lines = path.read_text(
                encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for index, line in enumerate(lines):
            if pattern.search(line):
                sites.append({
                    "path": path.relative_to(root).as_posix(),
                    "line": index + 1,
                })
    return sites


def parse_register(text):
    """Parse markdown table rows into five-cell mappings."""
    rows, malformed = [], []
    for number, line in enumerate((text or "").splitlines(), 1):
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells and cells[0] in ("Skip site",) or (
                cells and set(cells[0]) <= set("-: ")):
            continue
        if len(cells) != COLUMNS:
            malformed.append({"line": number,
                              "detail": "expected 5 cells, got %d"
                              % len(cells)})
            continue
        rows.append({
            "line": number, "site": cells[0], "reason": cells[1],
            "owner": cells[2], "expiry": cells[3], "condition": cells[4],
        })
    return rows, malformed


def _window(root, relative_path, line_number):
    path = Path(root) / relative_path
    try:
        lines = path.read_text(
            encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    start = max(0, int(line_number) - 4)
    return "\n".join(lines[start:int(line_number) + 8])


def _split_marker(marker):
    text = (marker or "").strip()
    if ":" not in text:
        return None, None
    path, line = text.rsplit(":", 1)
    if not line.isdigit() or int(line) < 1:
        return None, None
    return path.strip(), int(line)


def check_register(root, register_rel=REGISTER_REL, as_of=None):
    """Reconcile the register against code. Returns a report mapping."""
    root = Path(root)
    as_of = as_of or date.today()
    sites = scan_skip_sites(root)
    site_markers = {"%s:%d" % (site["path"], site["line"]): site
                    for site in sites}
    register_path = root / register_rel
    text = register_path.read_text(encoding="utf-8") \
        if register_path.is_file() else ""
    rows, malformed = parse_register(text)
    violations = []

    def flag(kind, marker, detail):
        violations.append(
            {"kind": kind, "marker": marker, "detail": detail})

    for item in malformed:
        flag("malformed_register_row", "line %d" % item["line"],
             item["detail"])

    seen = {}
    for row in rows:
        marker = row["site"]
        if marker in seen:
            flag("duplicate_register_row", marker,
                 "row repeats a skip site already registered at line %d"
                 % seen[marker])
            continue
        seen[marker] = row["line"]
        path, line = _split_marker(marker)
        if path is None:
            flag("stale_register_row", marker,
                 "site marker is not a path:line pair")
            continue
        if marker not in site_markers:
            flag("stale_register_row", marker,
                 "no static skip site exists at this path and line")
            continue
        if _is_placeholder(row["reason"]):
            flag("empty_reason", marker, "reason cell is blank or unknown")
        owner = row["owner"]
        if _is_placeholder(owner) or len(owner) > 120 \
                or not owner.isprintable():
            flag("unknown_owner", marker,
                 "owner is missing, placeholder, or not printable text")
        expiry = row["expiry"]
        if _is_placeholder(expiry):
            flag("unknown_expiry", marker, "expiry is missing or placeholder")
        elif not _DATE.match(expiry):
            flag("bad_expiry", marker, "expiry is not YYYY-MM-DD")
        else:
            try:
                parsed = date.fromisoformat(expiry)
            except ValueError:
                flag("bad_expiry", marker, "expiry is not a real date")
            else:
                if parsed < as_of:
                    flag("expired", marker,
                         "expiry %s is before as_of %s"
                         % (expiry, as_of.isoformat()))
                elif (parsed - as_of).days > MAX_EXPIRY_DAYS:
                    flag("expiry_too_far", marker,
                         "expiry %s is more than %d days after as_of %s"
                         % (expiry, MAX_EXPIRY_DAYS, as_of.isoformat()))
        condition = row["condition"]
        if _is_placeholder(condition):
            flag("unknown_condition", marker,
                 "unskip condition is missing or placeholder")
        else:
            window = _window(root, path, line)
            overlap = _tokens(condition) & _tokens(window)
            if not overlap:
                flag("ungrounded_condition", marker,
                     "unskip condition shares no code token with the "
                     "skip site window, so code does not enforce it")

    for marker in sorted(site_markers):
        if marker not in seen:
            flag("missing_register_row", marker,
                 "static skip site has no register row")

    counts = {
        "sites": len(sites),
        "register_rows": len(rows),
        "matched_sites": len(set(site_markers) & set(seen)),
        "unknown_owner": sum(1 for v in violations
                             if v["kind"] == "unknown_owner"),
        "unknown_expiry": sum(1 for v in violations
                              if v["kind"] == "unknown_expiry"),
        "unknown_condition": sum(1 for v in violations
                                 if v["kind"] == "unknown_condition"),
        "missing_rows": sum(1 for v in violations
                            if v["kind"] == "missing_register_row"),
        "stale_rows": sum(1 for v in violations
                          if v["kind"] == "stale_register_row"),
        "other_violations": sum(
            1 for v in violations if v["kind"] not in (
                "unknown_owner", "unknown_expiry", "unknown_condition",
                "missing_register_row", "stale_register_row")),
    }
    return {
        "as_of": as_of.isoformat(),
        "register": register_rel,
        "counts": counts,
        "violations": violations,
        "clean": not violations,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Mechanically reconcile the QA skip register with code")
    parser.add_argument("--root", default=".")
    parser.add_argument("--register", default=REGISTER_REL)
    parser.add_argument("--as-of", default=None,
                        help="date for expiry checks, YYYY-MM-DD")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    as_of = date.fromisoformat(args.as_of) if args.as_of else date.today()
    try:
        report = check_register(args.root, args.register, as_of=as_of)
    except ValueError as exc:
        print("REFUSED: --as-of is not a real date: %s" % exc)
        return 2
    counts = report["counts"]
    print(
        "Skip register truth: sites %d, register rows %d, matched %d, "
        "missing rows %d, stale rows %d, unknown owner %d, unknown "
        "expiry %d, unknown condition %d, other violations %d"
        % (counts["sites"], counts["register_rows"],
           counts["matched_sites"], counts["missing_rows"],
           counts["stale_rows"], counts["unknown_owner"],
           counts["unknown_expiry"], counts["unknown_condition"],
           counts["other_violations"]))
    for item in report["violations"]:
        print("%s %s: %s"
              % (item["kind"].upper(), item["marker"], item["detail"]))
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["clean"] else 1


if __name__ == "__main__":
    sys.exit(main())
