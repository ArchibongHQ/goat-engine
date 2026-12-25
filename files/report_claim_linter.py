"""Deterministic reporting discipline checker for coordinator reports.

Solution S6, 25 December 2026. A report claim is not evidence. Words that
claim an outcome need an evidence pointer in the same sentence or stage
entry: a link, a file path, a named head or generation, a receipt, or test
output. Stage fields stay separate. A lane claim forwarded without
coordinator artefact verification is flagged, never forwarded as fact.

This module reads report text only. It never edits the report, so exact
booking codes and load links stay byte for byte as written.
"""

import argparse
import json
import re
import sys


STAGE_FIELDS = ("recorded", "built", "merged", "live", "delivered", "proven")

CLAIM_WORDS = (
    "fixed",
    "permanent",
    "permanently",
    "live",
    "done",
    "proven",
    "adopted",
    "consumed",
    "shipped",
    "complete",
    "completed",
)

COORDINATOR_CHECKLIST = (
    "Read the artefact yourself before reporting. A lane claim is a lead, never a fact.",
    "Name the generation identity and the code head the artefact binds to, and check both match the report.",
    "Open the board artefact field that reflects the directive. Existence in a file is not consumption.",
    "Check recorded, built, merged, live, delivered and proven as six separate stage values with separate evidence.",
    "For every outcome word, fixed, permanent, live, done, proven, adopted or consumed, attach the evidence pointer in the same sentence.",
    "Recount the numbers from the artefact. Do not forward a lane count you have not reproduced.",
    "Name every violated or unproven directive row and its owner. Silence about a row reads as a pass.",
    "Preserve exact booking codes and load links byte for byte. Never retype a code from memory.",
    "State what is not proven in plain words beside what is proven, with Nigerian time on every time claim.",
)

_EVIDENCE_RE = re.compile(
    r"(sandbox://\S+|https?://\S+"
    r"|\b[\w./-]+\.(?:py|json|jsonl|md|html|log|txt)\b"
    r"|\b(?:head|commit|branch|generation|receipt|hash|sha-?256)\b[^.;]{0,60}"
    r"|\b\d{4}-\d{2}-\d{2}-[\w-]+\b"
    r"|\b\d+\s+(?:tests?\s+)?(?:passed|pass|ok)\b"
    r"|\btest output\b|\bartefact field\b|\bfield\s+`[^`]+`)",
    re.IGNORECASE,
)

_NEGATION_RE = re.compile(
    r"\b(not|no|never|zero|unproven|without|absent|missing|empty|null|held|blocked)\b",
    re.IGNORECASE,
)

_STAGE_LABEL_RE = re.compile(
    r"\b(recorded|built|merged|live|delivered|proven)\s*:", re.IGNORECASE
)

_SMOOTHING_PAIRS = (
    ("merged", "live"),
    ("built", "proven"),
    ("built", "live"),
    ("recorded", "built"),
    ("merged", "delivered"),
    ("present", "adopted"),
    ("acquired", "consumed"),
    ("answered", "consumed"),
    ("exists", "consumed"),
    ("done", "live"),
    ("fixed", "live"),
)

_SHORTHAND = {
    "xG": "expected goals",
    "EV": "expected value",
    "GG": "both teams to score",
    "BTTS": "both teams to score",
    "DNB": "draw no bet",
    "FT": "full time",
    "HT": "half time",
    "P0": "priority zero",
    "P1": "priority one",
    "QA": "quality assurance",
    "TBD": "to be decided",
    "ETA": "estimated time of arrival",
}

_BANNED_DASHES = {"\u2014": "em dash", "\u2013": "en dash", "\u2212": "unicode minus"}


def _sentences(text):
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [part.strip() for part in parts if part.strip()]


def _has_evidence(segment):
    return bool(_EVIDENCE_RE.search(segment))


def _claim_is_negated(sentence, match_start):
    window = sentence[max(0, match_start - 48):match_start]
    return bool(_NEGATION_RE.search(window))


def _affirmative_claim(sentence, word):
    for match in re.finditer(r"\b" + re.escape(word) + r"\b", sentence, re.IGNORECASE):
        after = sentence[match.end():match.end() + 12]
        if re.match(r"\s*:\s*(no|not|never)\b", after, re.IGNORECASE):
            continue
        if _claim_is_negated(sentence, match.start()):
            continue
        return match
    return None


def _finding(code, detail, sentence=""):
    return {"code": code, "detail": detail, "sentence": sentence[:240]}


def _stage_entries(text):
    matches = list(_STAGE_LABEL_RE.finditer(text))
    entries = {}
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        segment = text[match.end():end].strip()
        # A stage value ends at its sentence end. Later prose is not evidence
        # for this stage, so one evidence pointer cannot cover six stages.
        segment = re.split(r"(?<=[.!?])\s+", segment, maxsplit=1)[0]
        entries.setdefault(match.group(1).lower(), []).append(segment)
    return entries


def lint_report(text, facts=None, expected_codes=None):
    """Return {"ok": bool, "findings": [...]} for one report text.

    facts carries artefact truth the coordinator already verified, for
    contradiction checks. Known keys: three_odds_manifest, merged_scope,
    oracle_views, expected_goals_consumed, live, delivered, proven.
    expected_codes lists exact booking codes that must appear byte for byte.
    """
    facts = facts or {}
    findings = []
    sentences = _sentences(text)

    for char, name in _BANNED_DASHES.items():
        if char in text:
            findings.append(_finding("BANNED_DASH", "Report contains a banned " + name + "."))

    entries = _stage_entries(text)
    for field in STAGE_FIELDS:
        if field not in entries:
            findings.append(_finding(
                "MISSING_STAGE_FIELD",
                "Mandatory stage field '" + field + "' is missing. "
                "Recorded, built, merged, live, delivered and proven stay separate.",
            ))
    for field, segments in entries.items():
        for segment in segments:
            value = segment.strip().lower()
            if value.startswith("yes") and not _has_evidence(segment):
                findings.append(_finding(
                    "CLAIM_WITHOUT_EVIDENCE",
                    "Stage '" + field + "' claims yes with no evidence pointer "
                    "in its own entry. Attach a link, path, head, generation, "
                    "receipt or test output.",
                    field + ": " + segment,
                ))

    for sentence in sentences:
        lower = sentence.lower()
        for first, second in _SMOOTHING_PAIRS:
            pattern = (
                r"\b" + first + r"\b[^.;]{0,40}?\b(?:and|so|therefore|thus|/)\b"
                r"[^.;]{0,24}?\b" + second + r"\b"
            )
            match = re.search(pattern, lower)
            if match and not _claim_is_negated(sentence, match.start()):
                findings.append(_finding(
                    "STAGE_SMOOTHING",
                    "'" + first + "' does not prove '" + second + "'. "
                    "State each stage separately with its own evidence.",
                    sentence,
                ))
        if re.search(r"\b(recorded|built|merged|live|delivered|proven)\s*/\s*"
                     r"(recorded|built|merged|live|delivered|proven)\s*:", lower):
            findings.append(_finding(
                "STAGE_SMOOTHING",
                "Combined stage label joins two stages into one value. "
                "Give each stage its own field.",
                sentence,
            ))

        lane_match = re.search(
            r"\blane\s+\d+\b[^.;]{0,60}?\b(reports?|says?|claims?|states?|found)\b",
            lower,
        )
        if lane_match:
            claimed = [word for word in CLAIM_WORDS if _affirmative_claim(sentence, word)]
            verified = re.search(
                r"\b(verified|recounted|reproduced|read the artefact|checked the artefact)\b",
                lower,
            )
            if claimed and not (verified and _has_evidence(sentence)):
                findings.append(_finding(
                    "LANE_CLAIM_UNVERIFIED",
                    "Lane claim forwarded as fact for: " + ", ".join(sorted(set(claimed)))
                    + ". Coordinator verifies the artefact and attaches evidence, "
                    "or reports it as an unverified lane claim.",
                    sentence,
                ))

        for word in CLAIM_WORDS:
            match = _affirmative_claim(sentence, word)
            if not match:
                continue
            # Stage labels are judged by their own entry above. A bare
            # "Live: no" or "Proven: targeted tests only, 9 tests passed"
            # reaches here only when the value itself claims the outcome.
            if re.match(r"\s*:", sentence[match.end():match.end() + 4]):
                continue
            if not _has_evidence(sentence):
                findings.append(_finding(
                    "CLAIM_WITHOUT_EVIDENCE",
                    "Outcome word '" + word + "' has no evidence pointer in its "
                    "sentence. Attach a link, path, head, generation, receipt "
                    "or test output, or state the stage plainly without the word.",
                    sentence,
                ))

        for token, expansion in _SHORTHAND.items():
            token_re = r"(?<![\w-])" + re.escape(token) + r"\+?(?![\w-])"
            if re.search(token_re, sentence) and expansion not in lower:
                findings.append(_finding(
                    "SHORTHAND",
                    "Shorthand '" + token + "' is not expanded. Write '"
                    + expansion + "' in full words first.",
                    sentence,
                ))

    whole = text.lower()
    if facts.get("three_odds_manifest", "present") in (None, "", "null", "empty"):
        if re.search(r"\b3 odds\b", whole) and re.search(
                r"\b(rebuilt|filled|fixed|ready|complete|done)\b", whole):
            if not re.search(r"\b3 odds\b[^.;]{0,80}\b(empty|null|missing|not)\b", whole):
                findings.append(_finding(
                    "CONTRADICTION_MANIFEST_NULL",
                    "Report claims 3 odds progress while the verified manifest "
                    "value is null or empty. Name the artefact discrepancy "
                    "instead of reporting the rebuilt claim.",
                ))
    if facts.get("merged_scope") == "local" and _affirmative_claim(text, "live"):
        findings.append(_finding(
            "CONTRADICTION_LOCAL_NOT_LIVE",
            "Verified merge scope is local only, so a live claim contradicts "
            "the artefact. Merged locally is not live.",
        ))
    if facts.get("oracle_views") == "present_not_consumed" and _affirmative_claim(text, "adopted"):
        findings.append(_finding(
            "CONTRADICTION_PRESENT_NOT_ADOPTED",
            "Verified state is present and not consumed, so an adopted claim "
            "contradicts the artefact. Present is not adopted.",
        ))
    if facts.get("expected_goals_consumed") == 0 and _affirmative_claim(text, "consumed"):
        findings.append(_finding(
            "CONTRADICTION_ZERO_CONSUMED",
            "Verified expected goals consumption is zero, so a consumed claim "
            "contradicts the artefact. Acquired or answered is not consumed.",
        ))
    for key, code in (("live", "CONTRADICTION_NOT_LIVE"),
                      ("delivered", "CONTRADICTION_NOT_DELIVERED"),
                      ("proven", "CONTRADICTION_NOT_PROVEN")):
        if facts.get(key) is False and _affirmative_claim(text, key):
            findings.append(_finding(
                code,
                "Verified artefact state says " + key + " is false, so the "
                "report claim contradicts the artefact.",
            ))

    for code in expected_codes or []:
        if code not in text:
            findings.append(_finding(
                "EXACT_CODE_NOT_PRESERVED",
                "Exact code '" + code + "' does not appear byte for byte. "
                "Codes and load links are copied exactly, never retyped.",
            ))

    # One finding per code and sentence keeps the refusal readable.
    seen = set()
    unique = []
    for finding in findings:
        key = (finding["code"], finding["detail"], finding["sentence"])
        if key not in seen:
            seen.add(key)
            unique.append(finding)
    return {"ok": not unique, "findings": unique}


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Lint a coordinator report for stage and claim discipline.")
    parser.add_argument("path", nargs="?", help="Report file. Reads standard input when omitted.")
    parser.add_argument("--facts-json", help="Verified artefact facts as one JSON object.")
    parser.add_argument("--code", action="append", default=[],
                        help="Exact booking code that must appear byte for byte. Repeatable.")
    parser.add_argument("--checklist", action="store_true",
                        help="Print the coordinator artefact verification checklist and stop.")
    args = parser.parse_args(argv)
    if args.checklist:
        for index, line in enumerate(COORDINATOR_CHECKLIST, start=1):
            print(str(index) + ". " + line)
        return 0
    if args.path:
        with open(args.path, "r", encoding="utf-8") as handle:
            text = handle.read()
    else:
        text = sys.stdin.read()
    facts = json.loads(args.facts_json) if args.facts_json else None
    result = lint_report(text, facts=facts, expected_codes=args.code)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
