"""Reporting caller for the S6 report claim checker.

The coordinator writes a draft report and a facts JSON file holding
artefact truth read directly, then runs this gate before sending.
The checker runs exactly once. A pass means the facts record matched
the checker rules. It never proves the report true, and it grants
nothing: merge, enablement, booking, delivery, and halt lift stay
false in every answer. Exit 0 pass, 1 refuse, 2 invalid input.

Facts JSON shape: {"facts": {...}, "expected_codes": [...],
"grants": {...}}. Wrapper keys require the facts key beside them;
an omitted facts key is not an explicitly empty mapping. A flat
facts object with no wrapper keys is also accepted as the facts
mapping itself, and a flat empty object is the explicit no-truth
record. Exact codes may also come from repeatable --code arguments.
Any true grant refuses.
"""

import argparse
import json
import math
import sys

from report_claim_linter import (
    _hostile_code_char, lint_coordinator_draft,
    read_bounded_regular_file)

MAX_DRAFT_BYTES = 1024 * 1024
MAX_FACTS_BYTES = 64 * 1024
MAX_CODES = 50
MAX_CODE_CHARS = 128

GRANT_NAMES = ("merge", "enablement", "booking", "delivery", "halt_lift")
FACT_KEYS = frozenset((
    "three_odds_manifest", "merged_scope", "oracle_views",
    "expected_goals_consumed", "merged", "live", "delivered", "proven",
    "audience_names",
))


def _grants():
    return {name: False for name in GRANT_NAMES}


def _payload(ok, findings):
    return {"ok": ok, "findings": findings, "grants": _grants()}


def _invalid(detail):
    return 2, _payload(False, [{"code": "INVALID_INPUT", "detail": detail}])


def _read_bounded(path, limit, label):
    # Lane 5429, lane 5401 blocker 5: one bounded read helper
    # requiring a regular file serves the gate and the checker
    # command line, so a named pipe refuses by bound name
    # instead of blocking either surface.
    return read_bounded_regular_file(path, limit, label)


def _unknown_detail(label, unknown):
    # Lane 5364, root 5: the refusal detail stays bounded however
    # many tiny unknown keys arrive. The total is named and only
    # the first ten key lengths print, lengths only, never values.
    lengths = sorted(len(key) for key in unknown)
    shown = ", ".join(str(length) for length in lengths[:10])
    return (label + " refused (" + str(len(lengths))
            + " unknown keys, key lengths only, first "
            + str(min(10, len(lengths))) + ": " + shown + ")")


def _no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key refused "
                             "(key length " + str(len(key)) + ")")
        result[key] = value
    return result


def _no_constant(name):
    raise ValueError("nonstandard JSON constant refused: " + name)


def _finite_float(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("non-finite JSON number refused "
                         "(length " + str(len(text)) + ")")
    return value


def _parse_facts(raw):
    # Lane 5538, lane 5519 blocker 3 root: a raw facts string
    # subclass read as plain JSON text at the gate. The raw
    # text reads through the exact plain type only, beside
    # the checker profile and facts key surfaces.
    if type(raw) is not str:
        raise ValueError("facts JSON must be plain text")
    data = json.loads(raw, object_pairs_hook=_no_duplicates,
                      parse_constant=_no_constant,
                      parse_float=_finite_float)
    if type(data) is not dict:
        raise ValueError("facts JSON must be one object")
    if any(key in data for key in ("facts", "expected_codes", "grants")):
        unknown = set(data) - {"facts", "expected_codes", "grants"}
        if unknown:
            raise ValueError(_unknown_detail(
                "unknown facts wrapper keys", unknown))
        # Lane 5364, root 2: wrapper keys without a facts key
        # used to default facts to empty and defeat the required
        # facts boundary. The facts key must be present, even
        # where it is an explicitly empty mapping.
        if "facts" not in data:
            raise ValueError(
                "facts key is required beside wrapper keys; pass an "
                "explicitly empty facts mapping only where no "
                "artefact truth exists")
        facts = data["facts"]
        codes = data.get("expected_codes", [])
        grants = data.get("grants", {})
    else:
        facts, codes, grants = data, [], {}
    # Lane 5495, lane 5491 blocker 2: facts, codes and grants
    # read through exact plain types only at the gate beside
    # the checker, so a subclass shape refuses by name instead
    # of running caller code. JSON input already arrives plain.
    if type(facts) is not dict:
        raise ValueError("facts must be one object")
    unknown = set(facts) - FACT_KEYS
    if unknown:
        raise ValueError(_unknown_detail("unknown fact keys", unknown))
    if type(codes) is not list or not all(
            type(code) is str for code in codes):
        raise ValueError("expected_codes must be a list of strings")
    if type(grants) is not dict:
        raise ValueError("grants must be one object")
    unknown = set(grants) - set(GRANT_NAMES)
    if unknown:
        raise ValueError(_unknown_detail("unknown grant names", unknown))
    for name, value in grants.items():
        if type(value) is not bool:
            raise ValueError("grant " + name + " must be true or false")
    return facts, codes, grants


def _check_codes(codes):
    # Lane 5429, lane 5401 blocker 3: only characters below 32
    # refused, so a code carrying a bidi override or a C1
    # control read as a lawful shape at the gate too. The gate
    # shares the checker hostile character root, length only.
    # Lane 5495, lane 5491 blocker 2: a codes list subclass
    # whose length raises and a code string subclass whose
    # length raises crashed unnamed at the gate. The list and
    # each code read through exact plain types only, length
    # included, beside the checker surface. Honest plain list,
    # tuple and code shapes stay unchanged.
    if type(codes) not in (list, tuple):
        raise ValueError("exact codes must be a list of exact code strings")
    if len(codes) > MAX_CODES:
        raise ValueError("at most " + str(MAX_CODES) + " exact codes")
    for code in codes:
        if type(code) is not str or not code \
                or len(code) > MAX_CODE_CHARS or any(
                    _hostile_code_char(char) for char in code):
            raise ValueError("exact code shape is invalid")


def run(argv=None):
    parser = argparse.ArgumentParser(
        description="Gate one coordinator draft through the S6 checker once.")
    parser.add_argument("draft", help="Draft report file.")
    parser.add_argument("--facts", required=True,
                        help="Facts JSON file with verified artefact truth.")
    parser.add_argument("--code", action="append", default=[],
                        help="Exact code that must appear byte for byte. Repeatable.")
    args = parser.parse_args(argv)
    try:
        draft = _read_bounded(args.draft, MAX_DRAFT_BYTES, "draft")
        facts, codes, grants = _parse_facts(
            _read_bounded(args.facts, MAX_FACTS_BYTES, "facts"))
        codes = codes + list(args.code)
        _check_codes(codes)
    except OSError:
        return _invalid("input file could not be read "
                        "(path length only, value withheld)")
    except UnicodeDecodeError:
        return _invalid("input is not valid UTF-8 text")
    except RecursionError:
        return _invalid("facts JSON nesting is too deep, refused "
                        "(detail withheld, lengths only)")
    except ValueError as error:
        # Caller JSON errors are built above with lengths only. The
        # JSON decoder message carries position only, never values.
        return _invalid(str(error))
    true_grants = [name for name in GRANT_NAMES if grants.get(name)]
    try:
        result = lint_coordinator_draft(draft, facts=facts,
                                        expected_codes=codes)
    except RecursionError:
        return _invalid("facts JSON nesting is too deep, refused "
                        "(detail withheld, lengths only)")
    except ValueError as error:
        # Checker detail can echo a mistyped fact value at full
        # length. Name the known field and its value length only.
        message = str(error)
        for key in sorted(FACT_KEYS, key=len, reverse=True):
            if "facts['" + key + "']" in message and key in facts:
                value = facts[key]
                length = len(value) if isinstance(
                    value, (str, list, dict)) else len(repr(value))
                return _invalid("facts field " + key + " is invalid "
                                "(value length " + str(length) + ")")
        return _invalid("facts record is invalid "
                        "(detail withheld, lengths only)")
    # Draft sentences stay out of the answer, so an exact code in the
    # draft never echoes into a log through a finding.
    findings = []
    for finding in result["findings"]:
        clean = {key: value for key, value in finding.items()
                 if key != "sentence"}
        if clean.get("code") == "EXACT_CODE_NOT_PRESERVED":
            # The checker detail prints the code itself. A code never
            # echoes into a log through this caller: length only.
            lengths = ", ".join(str(len(code)) for code in codes)
            clean["detail"] = (
                "An exact code does not appear byte for byte as a "
                "whole token (code lengths only: " + lengths + "). "
                "Codes are copied exactly, never retyped.")
        if clean.get("code") == "DUPLICATE_STAGE_CONTRADICTION":
            # Checker detail joins the draft stage entries, so a code
            # in an entry would echo whole. Stage and length only.
            raw_detail = clean.get("detail")
            stage = "unknown"
            if isinstance(raw_detail, str):
                for name in ("recorded", "built", "merged", "live",
                             "delivered", "proven"):
                    if raw_detail.startswith("Stage '" + name + "'"):
                        stage = name
                        break
            length = len(raw_detail) if isinstance(raw_detail, str) else 0
            clean["detail"] = (
                "Stage '" + stage + "' carries contradictory entries "
                "(entry text withheld, detail length " + str(length)
                + "). One stage, one value, with its own evidence.")
        detail = clean.get("detail")
        if isinstance(detail, str) and len(detail) > 300:
            clean["detail"] = ("Finding detail withheld at length "
                               + str(len(detail))
                               + " (length only, value withheld).")
        findings.append(clean)
    for name in true_grants:
        findings.append({
            "code": "GRANT_TRUE",
            "detail": "Grant " + name + " is true in the facts record. "
                      "This gate grants nothing, so the draft refuses.",
        })
    ok = not findings
    return (0 if ok else 1), _payload(ok, findings)


def main(argv=None):
    code, payload = run(argv)
    print(json.dumps(payload, indent=2, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
