#!/usr/bin/env python3
"""Directive registry checker and lane brief lint.

Solution S1 permanent control. A lane brief that summarises a directive
instead of quoting the registry row fails before dispatch. The summary
replacing exact words is the defect this check exists to catch, so the
lint compares quote blocks character for character against
docs/directive-registry.json and refuses paraphrase.

Brief contract, one block per cited row:

    Registry rows: D04, D12
    > [D04 exact] "exact Peter words from the registry"
    > [D01 verbatim unknown] Unknown verbatim. Recorded substance only, not Peter words.
    Artefact field (D04): <artefact_field copied from the registry row>
    Summary (non-authoritative): <lane summary, never a substitute>

Usage:
    brief_lint.py [--registry PATH] BRIEF.md
    brief_lint.py --check-registry [--registry PATH]
    brief_lint.py --render-md [--registry PATH]

Exit 0 pass, 1 lint failures named, 2 usage or read error.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

DEFAULT_REGISTRY = pathlib.Path(__file__).resolve().parent.parent / "docs" / "directive-registry.json"
UNKNOWN_DECLARATION = "Unknown verbatim. Recorded substance only, not Peter words."
REQUIRED_ROW_FIELDS = (
    "id", "directive_summary", "summary_authoritative", "exact_peter_words",
    "verbatim_status", "date", "source", "scope", "artefact_field",
    "status", "owner", "superseded_by", "supersedes",
)


def load_registry(path: pathlib.Path) -> dict:
    return json.loads(path.read_text())


def check_registry(registry: dict) -> list[str]:
    failures = []
    rows = registry.get("rows")
    if not isinstance(rows, list) or not rows:
        return ["registry has no rows"]
    ids = [row.get("id") for row in rows]
    if len(ids) != len(set(ids)):
        failures.append("registry row identifiers are not unique")
    known = set(ids)
    for row in rows:
        rid = row.get("id", "<missing id>")
        for field in REQUIRED_ROW_FIELDS:
            if field not in row:
                failures.append(f"{rid}: missing field {field}")
        if row.get("summary_authoritative") is not False:
            failures.append(f"{rid}: summary_authoritative must be false, a summary never governs")
        status = row.get("verbatim_status")
        if status == "exact" and not row.get("exact_peter_words"):
            failures.append(f"{rid}: verbatim exact but exact_peter_words is empty")
        if status == "unknown" and row.get("exact_peter_words"):
            failures.append(f"{rid}: verbatim unknown but exact_peter_words carries wording, that wording would be presented as Peter words without proof")
        if status not in ("exact", "unknown"):
            failures.append(f"{rid}: verbatim_status {status!r} is not exact or unknown")
        target = row.get("superseded_by")
        if target is not None and target not in known:
            failures.append(f"{rid}: superseded_by {target} is not a registry row")
        for old in row.get("supersedes") or []:
            if old not in known:
                failures.append(f"{rid}: supersedes {old} is not a registry row")
    return failures


def render_md(registry: dict) -> str:
    lines = [
        "# Directive Registry",
        "",
        "Exact Peter words in this registry govern. Every summary below is",
        "labelled non-authoritative and never substitutes for the quote.",
        "Where verbatim is unknown, no wording may be presented as Peter",
        "words. A lane brief must cite registry row identifiers, quote each",
        "cited row exactly or declare verbatim unknown, and name the",
        "artefact field where the directive will be reflected. The brief",
        "lint in scripts/brief_lint.py enforces this before dispatch.",
        "",
        "This file is rendered from docs/directive-registry.json by",
        "scripts/brief_lint.py --render-md. Edit the json, then re-render.",
        "The test suite fails when the two drift apart.",
        "",
    ]
    for row in registry["rows"]:
        lines.append(f"## {row['id']}")
        lines.append("")
        lines.append(f"Summary (non-authoritative): {row['directive_summary']}")
        lines.append("")
        if row["verbatim_status"] == "exact":
            lines.append(f'> [{row["id"]} exact] "{row["exact_peter_words"]}"')
        else:
            lines.append(f'> [{row["id"]} verbatim unknown] {UNKNOWN_DECLARATION}')
            lines.append("")
            lines.append(f"Recorded substance, not Peter words: {row['verbatim_note']}")
        lines.append("")
        lines.append(f"Date: {row['date']}")
        lines.append("")
        lines.append(f"Source: {row['source']}")
        lines.append("")
        lines.append(f"Scope (non-authoritative summary): {row['scope']}")
        lines.append("")
        lines.append(f"Artefact field ({row['id']}): {row['artefact_field']}")
        lines.append("")
        lines.append(f"Status: {row['status']}. Owner: {row['owner']}.")
        lines.append("")
        superseded = row["superseded_by"] or "none"
        supersedes = ", ".join(row["supersedes"]) or "none"
        lines.append(f"Superseded by: {superseded}. Supersedes: {supersedes}.")
        lines.append("")
    return "\n".join(lines)


def lint_brief(text: str, registry: dict) -> list[str]:
    failures = []
    rows = {row["id"]: row for row in registry["rows"]}

    cited = []
    for match in re.finditer(r"^Registry rows:\s*(.+)$", text, re.MULTILINE):
        cited.extend(re.findall(r"D\d+", match.group(1)))
    if not cited:
        failures.append(
            "brief cites no registry rows. Add a 'Registry rows: Dxx' line. "
            "A brief written from summary alone is the defect S1 exists to stop."
        )
        return failures
    if len(cited) != len(set(cited)):
        failures.append("brief cites a registry row more than once")
    for rid in cited:
        if rid not in rows:
            failures.append(f"{rid}: cited row is not in the registry")

    quote_blocks = {}
    for match in re.finditer(r'^> \[(D\d+) (exact|verbatim unknown)\] ?(.*)$', text, re.MULTILINE):
        quote_blocks.setdefault(match.group(1), []).append((match.group(2), match.group(3).strip()))
    for rid in quote_blocks:
        if rid not in cited:
            failures.append(f"{rid}: quote block present but row not cited in Registry rows line")

    for rid in cited:
        row = rows.get(rid)
        if row is None:
            continue
        blocks = quote_blocks.get(rid, [])
        if len(blocks) != 1:
            failures.append(f"{rid}: exactly one quote block required, found {len(blocks)}")
            continue
        kind, payload = blocks[0]
        if row["verbatim_status"] == "exact":
            expected = f'"{row["exact_peter_words"]}"'
            if kind != "exact" or payload != expected:
                failures.append(
                    f"{rid}: quote block does not match registry exact words character "
                    f"for character. Expected: > [{rid} exact] {expected}"
                )
        else:
            if kind == "exact":
                failures.append(
                    f"{rid}: verbatim is unknown in the registry, so the brief must not "
                    "present any wording as Peter exact words"
                )
            elif payload != UNKNOWN_DECLARATION:
                failures.append(
                    f"{rid}: verbatim unknown declaration must read exactly: "
                    f"> [{rid} verbatim unknown] {UNKNOWN_DECLARATION}"
                )
        artefact_line = f"Artefact field ({rid}): {row['artefact_field']}"
        if artefact_line not in text:
            failures.append(
                f"{rid}: brief must name where the directive will be reflected, "
                f"exact line: {artefact_line}"
            )
        target = row.get("superseded_by")
        if target and target not in cited:
            failures.append(
                f"{rid}: row is superseded by {target}, cite the superseding row "
                "as well so the brief cannot run on a replaced directive"
            )

    if "Summary (non-authoritative):" not in text:
        failures.append(
            "brief must carry its summary under the exact label "
            "'Summary (non-authoritative):' so the summary can never be read as the directive"
        )
    for match in re.finditer(r"^Summary(?! \(non-authoritative\))[:\s].*$", text, re.MULTILINE):
        failures.append(f"summary label without non-authoritative marking: {match.group(0)!r}")

    for line in text.splitlines():
        if line.startswith("> ["):
            continue
        if "\u2014" in line or "\u2013" in line:
            failures.append(f"banned dash outside a quote block: {line.strip()!r}")
            break
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("brief", nargs="?", help="brief markdown file to lint")
    parser.add_argument("--registry", type=pathlib.Path, default=DEFAULT_REGISTRY)
    parser.add_argument("--check-registry", action="store_true")
    parser.add_argument("--render-md", action="store_true")
    args = parser.parse_args(argv)
    try:
        registry = load_registry(args.registry)
    except (OSError, json.JSONDecodeError) as error:
        print(f"FAIL cannot read registry {args.registry}: {error}")
        return 2
    failures = check_registry(registry)
    if failures:
        for failure in failures:
            print(f"FAIL registry: {failure}")
        return 1
    if args.render_md:
        print(render_md(registry), end="")
        return 0
    if args.check_registry:
        exact = sum(1 for r in registry["rows"] if r["verbatim_status"] == "exact")
        print(f"PASS registry rows {len(registry['rows'])} exact {exact} "
              f"unknown {len(registry['rows']) - exact}")
        return 0
    if not args.brief:
        parser.print_usage(sys.stderr)
        return 2
    try:
        text = pathlib.Path(args.brief).read_text()
    except OSError as error:
        print(f"FAIL cannot read brief {args.brief}: {error}")
        return 2
    failures = lint_brief(text, registry)
    if failures:
        for failure in failures:
            print(f"FAIL {failure}")
        return 1
    cited = re.findall(r"^Registry rows:\s*(.+)$", text, re.MULTILINE)
    ids = re.findall(r"D\d+", " ".join(cited))
    print(f"PASS brief cites {', '.join(ids)} with exact quotes and artefact fields")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
