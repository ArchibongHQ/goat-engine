"""Deterministic reporting discipline checker for coordinator reports.

Solution S6, 25 December 2026, repaired in lane 251 after the lane 241
independent review. A report claim is not evidence. Words that claim an
outcome need an evidence pointer in the same sentence or stage entry: a
link, a file path, a named head or generation with an identifier, a
receipt with a number, or test output with counts. Stage fields stay
separate, and any affirmative stage value needs its own evidence, not
only the word yes. A lane claim forwarded without coordinator artefact
verification is flagged, never forwarded as fact.

Known limits, named plainly. The claim vocabulary is a named list of
common reporting outcome words and synonyms; it will never be complete.
Evidence shape is checked, evidence relevance and truth are not: a path
to an unrelated file passes shape, so verified facts supplied by the
caller carry the truth load through contradiction checks. Shorthand
coverage is a named token list.

This module reads report text only. It never edits the report, so exact
booking codes and load links stay byte for byte as written.
"""

import argparse
import json
import re
import sys


STAGE_FIELDS = ("recorded", "built", "merged", "live", "delivered", "proven")

# Outcome claim vocabulary. Single words first, then phrase patterns.
# Lane 251 widened this from the lane 236 list after review probes showed
# ordinary synonyms sailing through: resolved, closed, deployed, ready,
# sorted, handled, landed, fixes, completes, in production.
CLAIM_WORDS = (
    "fixed",
    "fixes",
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
    "completes",
    "resolved",
    "closed",
    "deployed",
    "sorted",
    "handled",
    "landed",
    "delivered",
    "sent",
)

# Phrase claims: label, pattern. Ready for review or decision is a
# request for a person, not an outcome claim, so those forms are exempt.
# Working alone is ordinary lane activity, so only outcome shapes count.
# Green counts only where it claims a suite, test, gate or build result.
CLAIM_PHRASES = (
    ("in production", r"\bin production\b"),
    ("ready", r"\bready\b(?!\s+(?:for\s+(?:review|decision|your|peter|a\s+tap)|when\s+you))"),
    ("working", r"\b(?:is\s+working|working\s+(?:for|live|now|as\s+intended|end\s+to\s+end))\b"),
    ("green", r"\b(?:suite|tests?|gate|build)\b[^.;]{0,30}?\bgreen\b"
              r"|\bgreen\b[^.;]{0,30}?\b(?:suite|tests?|gate|build)\b"),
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

# Evidence shape, tightened in lane 251. A head or commit needs a
# hexadecimal identifier, a receipt needs a number, a generation needs an
# identifier carrying a digit, and a bare document file name is not a
# pointer: a path, link or sandbox reference is.
_EVIDENCE_RE = re.compile(
    r"(sandbox://\S+|https?://\S+"
    r"|(?:[\w.-]+/)+[\w.-]+\.(?:py|json|jsonl|md|html|log|txt)\b"
    r"|\b(?:head|commit)\s+`?[0-9a-f]{7,40}\b"
    r"|\bbranch\s+[\w.-]+/[\w./-]+"
    r"|\bgeneration\s+`?[\w-]*\d[\w-]*"
    r"|\breceipt\b[^.;]{0,24}?\b(?:message\s+)?\d[\w-]*\b"
    r"|\bmessage\s+\d+\b"
    r"|\b(?:hash|sha-?256)\s+`?[0-9a-f]{8,64}\b"
    r"|\b\d{4}-\d{2}-\d{2}-[\w-]+\b"
    r"|\b\d+\s+(?:tests?\s+)?(?:passed|pass|ok)\b"
    r"|\bfield\s+`[^`]+`)",
    re.IGNORECASE,
)

_STAGE_LABEL_RE = re.compile(
    r"\b(recorded|built|merged|live|delivered|proven)\s*:", re.IGNORECASE
)

_SMOOTHING_PAIRS = (
    ("merged", "live"),
    ("merged", "deployed"),
    ("built", "proven"),
    ("built", "live"),
    ("built", "deployed"),
    ("recorded", "built"),
    ("merged", "delivered"),
    ("present", "adopted"),
    ("present", "working"),
    ("acquired", "consumed"),
    ("answered", "consumed"),
    ("exists", "consumed"),
    ("done", "live"),
    ("fixed", "live"),
)

# Shorthand token, expansion, case-insensitive flag. Tokens that are not
# ordinary words match in any case. FT, HT and QA stay case sensitive so
# ordinary lowercase words are not flagged.
_SHORTHAND = {
    "xG": ("expected goals", True),
    "EV": ("expected value", True),
    "GG": ("both teams to score", True),
    "BTTS": ("both teams to score", True),
    "DNB": ("draw no bet", True),
    "CLV": ("closing line value", True),
    "ROI": ("return on investment", True),
    "FT": ("full time", False),
    "HT": ("half time", False),
    "P0": ("priority zero", False),
    "P1": ("priority one", False),
    "QA": ("quality assurance", False),
    "TBD": ("to be decided", True),
    "ETA": ("estimated time of arrival", True),
}

_BANNED_DASHES = {
    "\u2014": "em dash",
    "\u2013": "en dash",
    "\u2212": "unicode minus",
    "\u2012": "figure dash",
    "\u2015": "horizontal bar",
}

# A negation counts only when it directly governs the claim word.
# Not merely fixed and no longer broken followed by a separate clause
# must not silence a later claim, so merely, only, just and simply are
# excluded adverbs, and words such as empty, missing and null are not
# negation at all for claim purposes.
_NEGATION_BEFORE_RE = re.compile(
    r"(?:\bnot\s+(?:yet\s+|fully\s+|currently\s+)?"
    r"|\bnever\s+"
    r"|\bno\s+longer\s+"
    r"|\bno\s+"
    r"|\b(?:nothing|none)\s+(?:was\s+|were\s+)?"
    r"|\b(?:isn|aren|wasn|weren|hasn|haven|hadn|doesn|don|can|couldn|won|wouldn)'t\s+"
    r"|\bcannot\s+"
    r"|\bwithout\s+being\s+"
    r"|\byet\s+to\s+be\s+"
    r"|\bstill\s+not\s+"
    r"|\bnon-)$",
    re.IGNORECASE,
)

_NEGATIVE_STAGE_STARTS = (
    "no", "not", "never", "none", "nothing", "zero", "held", "blocked",
    "pending", "owed", "missing", "absent", "unknown", "unproven",
    "false", "n/a", "local only", "branch only", "record only",
    "not yet", "still no", "no board", "no codes",
)


def _sentences(text):
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [part.strip() for part in parts if part.strip()]


def _has_evidence(segment):
    return bool(_EVIDENCE_RE.search(segment))


def _mask_quoted(sentence):
    """Blank quoted spans and the-word mentions, keeping length.

    Discussing a claim word is not claiming it. The word fixed must not
    appear, and a quoted live, are rule talk. Evidence checks still read
    the original sentence.
    """
    chars = list(sentence)
    for pattern in (r'"[^"]*"', "\u201c[^\u201d]*\u201d", r"`[^`]*`"):
        for match in re.finditer(pattern, sentence):
            for index in range(match.start(), match.end()):
                chars[index] = " "
    masked = "".join(chars)
    masked = re.sub(
        r"\bthe\s+word\s+(\w+)",
        lambda match: "the word " + " " * len(match.group(1)),
        masked,
        flags=re.IGNORECASE,
    )
    return masked


def _claim_is_negated(sentence, match_start):
    window = sentence[max(0, match_start - 32):match_start]
    return bool(_NEGATION_BEFORE_RE.search(window))


def _affirmative_matches(sentence, pattern):
    masked = _mask_quoted(sentence)
    for match in re.finditer(pattern, masked, re.IGNORECASE):
        after = masked[match.end():match.end() + 16]
        if re.match(r"\s*:\s*(no|not|never)\b", after, re.IGNORECASE):
            continue
        if _claim_is_negated(masked, match.start()):
            continue
        yield match


def _affirmative_claim(sentence, word):
    for match in _affirmative_matches(sentence, r"\b" + re.escape(word) + r"\b"):
        return match
    return None


def _claimed_labels(sentence):
    labels = [word for word in CLAIM_WORDS if _affirmative_claim(sentence, word)]
    for label, pattern in CLAIM_PHRASES:
        if any(True for _ in _affirmative_matches(sentence, pattern)):
            labels.append(label)
    return labels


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


def _stage_polarity(segment):
    value = segment.strip().lower().strip("*_` ").rstrip(".;")
    if not value:
        return "unknown"
    for start in _NEGATIVE_STAGE_STARTS:
        if value == start or value.startswith(start + " ") or value.startswith(start + ","):
            return "negative"
    return "affirmative"


def lint_report(text, facts=None, expected_codes=None, profile="coordinator"):
    """Return {"ok": bool, "findings": [...]} for one report text.

    facts carries artefact truth the coordinator already verified, for
    contradiction checks. Known keys: three_odds_manifest, merged_scope,
    oracle_views, expected_goals_consumed, live, delivered, proven.
    expected_codes lists exact booking codes that must appear byte for
    byte as whole tokens. Profile coordinator requires the six stage
    fields. Profile channel is for delivery messages, which carry no
    stage fields: claim, shorthand, dash, exact code, lane claim and
    contradiction checks stay on, stage checks stay off.
    """
    if profile not in ("coordinator", "channel"):
        raise ValueError("profile must be coordinator or channel")
    facts = facts or {}
    findings = []
    sentences = _sentences(text)

    for char, name in _BANNED_DASHES.items():
        if char in text:
            findings.append(_finding("BANNED_DASH", "Report contains a banned " + name + "."))

    if profile == "coordinator":
        entries = _stage_entries(text)
        for field in STAGE_FIELDS:
            if field not in entries:
                findings.append(_finding(
                    "MISSING_STAGE_FIELD",
                    "Mandatory stage field '" + field + "' is missing. "
                    "Recorded, built, merged, live, delivered and proven stay separate.",
                ))
        for field, segments in entries.items():
            polarities = [_stage_polarity(segment) for segment in segments]
            if len(segments) > 1 and len(set(polarities)) > 1:
                findings.append(_finding(
                    "DUPLICATE_STAGE_CONTRADICTION",
                    "Stage '" + field + "' carries contradictory entries: "
                    + " | ".join(segment.strip() for segment in segments)
                    + ". One stage, one value, with its own evidence.",
                ))
            for segment, polarity in zip(segments, polarities):
                if polarity != "negative" and not _has_evidence(segment):
                    findings.append(_finding(
                        "CLAIM_WITHOUT_EVIDENCE",
                        "Stage '" + field + "' claims an affirmative value with no "
                        "evidence pointer in its own entry. Attach a link, path, "
                        "head with identifier, generation, receipt number or test "
                        "output, or state the stage as no with the reason.",
                        field + ": " + segment,
                    ))

    verified_escape = any(
        re.search(r"\b(coordinator\s+verified|verified\s+the\s+artefact|recounted|"
                  r"reproduced|read\s+the\s+artefact|checked\s+the\s+artefact)\b",
                  candidate.lower()) and _has_evidence(candidate)
        for candidate in sentences)
    for sentence in sentences:
        lower = sentence.lower()
        masked = _mask_quoted(sentence)
        for first, second in _SMOOTHING_PAIRS:
            pattern = (
                r"\b" + first + r"\b[^.;]{0,40}?\b(?:and|so|therefore|thus|/)\b"
                r"[^.;]{0,24}?\b" + second + r"\b"
            )
            match = re.search(pattern, masked, re.IGNORECASE)
            if match and not _claim_is_negated(masked, match.start()):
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
            r"(?:\blane\s+\d+\b[^.;]{0,60}?\b(?:reports?|says?|claims?|states?|found|"
            r"confirms?|verified|completed|finished|delivered|built|fixed|resolved|closed)\b"
            r"|\baccording\s+to\s+lane\s+\d+\b"
            r"|\blane\s+\d+\s+(?:record|report)\s+(?:says|shows|states)\b)",
            lower,
        )
        if lane_match:
            claimed = _claimed_labels(sentence)
            if claimed and not verified_escape:
                findings.append(_finding(
                    "LANE_CLAIM_UNVERIFIED",
                    "Lane claim forwarded as fact for: " + ", ".join(sorted(set(claimed)))
                    + ". Coordinator verifies the artefact and attaches evidence, "
                    "or reports it as an unverified lane claim.",
                    sentence,
                ))

        if lane_match and verified_escape:
            claimed_labels = []
        else:
            claimed_labels = _claimed_labels(sentence)
        for label in claimed_labels:
            # Stage labels are judged by their own entry above.
            label_pattern = dict(CLAIM_PHRASES).get(
                label, r"\b" + re.escape(label) + r"\b")
            matches = list(_affirmative_matches(sentence, label_pattern))
            if matches and all(
                    re.match(r"\s*:", sentence[match.end():match.end() + 4])
                    for match in matches):
                continue
            if not _has_evidence(sentence):
                findings.append(_finding(
                    "CLAIM_WITHOUT_EVIDENCE",
                    "Outcome word '" + label + "' has no evidence pointer in its "
                    "sentence. Attach a link, path, head with identifier, "
                    "generation, receipt number or test output, or state the "
                    "stage plainly without the word.",
                    sentence,
                ))

        for token, (expansion, any_case) in _SHORTHAND.items():
            token_re = r"(?<![\w-])" + re.escape(token) + r"\+?(?![\w-])"
            flags = re.IGNORECASE if any_case else 0
            if re.search(token_re, sentence, flags) and expansion not in lower:
                findings.append(_finding(
                    "SHORTHAND",
                    "Shorthand '" + token + "' is not expanded. Write '"
                    + expansion + "' in full words first.",
                    sentence,
                ))

    whole = text.lower()
    if facts.get("three_odds_manifest", "present") in (None, "", "null", "empty"):
        progress = re.search(
            r"\b3\s+odds\b[^.]{0,120}?\b(rebuilt|filled|fixed|ready|complete|done|"
            r"resolved|closed|working)\b", whole)
        discrepancy_stated = re.search(
            r"\b3\s+odds\b[^.]{0,200}?\b(manifest)\b[^.]{0,80}?\b(null|empty)\b"
            r"[^.]{0,120}?\b(discrepancy|stale|mismatch)\b", whole)
        if progress and not (discrepancy_stated and _has_evidence(text)):
            findings.append(_finding(
                "CONTRADICTION_MANIFEST_NULL",
                "Report claims 3 odds progress while the verified manifest "
                "value is null or empty. Name the artefact discrepancy as "
                "the conclusion, with the artefact path, instead of "
                "reporting the rebuilt claim.",
            ))
    live_claim = (_affirmative_claim(text, "live")
                  or _affirmative_claim(text, "deployed")
                  or any(True for _ in _affirmative_matches(text, r"\bin production\b")))
    if facts.get("merged_scope") == "local" and live_claim:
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
    synonym_claims = {
        "live": live_claim,
        "delivered": (_affirmative_claim(text, "delivered")
                      or _affirmative_claim(text, "shipped")),
        "proven": _affirmative_claim(text, "proven"),
    }
    for key, code in (("live", "CONTRADICTION_NOT_LIVE"),
                      ("delivered", "CONTRADICTION_NOT_DELIVERED"),
                      ("proven", "CONTRADICTION_NOT_PROVEN")):
        if facts.get(key) is False and synonym_claims[key]:
            findings.append(_finding(
                code,
                "Verified artefact state says " + key + " is false, so the "
                "report claim contradicts the artefact.",
            ))

    for code in expected_codes or []:
        token_re = r"(?<![A-Za-z0-9-])" + re.escape(code) + r"(?![A-Za-z0-9-])"
        if not re.search(token_re, text):
            findings.append(_finding(
                "EXACT_CODE_NOT_PRESERVED",
                "Exact code '" + code + "' does not appear byte for byte as a "
                "whole token. Codes and load links are copied exactly, never "
                "retyped, and a longer string containing the code is not the code.",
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


def lint_coordinator_draft(text, facts=None, expected_codes=None):
    """Pre-send boundary for coordinator update drafts.

    The coordinator writes the draft to a file, calls this with verified
    facts from artefacts read directly and exact codes where codes print,
    and sends only on ok. A refused draft is rewritten, never sent.
    Channel builders use lint_report with profile channel instead.
    """
    return lint_report(text, facts=facts, expected_codes=expected_codes,
                       profile="coordinator")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Lint a coordinator report for stage and claim discipline.")
    parser.add_argument("path", nargs="?", help="Report file. Reads standard input when omitted.")
    parser.add_argument("--facts-json", help="Verified artefact facts as one JSON object.")
    parser.add_argument("--code", action="append", default=[],
                        help="Exact booking code that must appear byte for byte. Repeatable.")
    parser.add_argument("--profile", choices=("coordinator", "channel"),
                        default="coordinator",
                        help="Coordinator requires stage fields. Channel is for delivery messages.")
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
    result = lint_report(text, facts=facts, expected_codes=args.code,
                         profile=args.profile)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
