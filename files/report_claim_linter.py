"""Deterministic reporting discipline checker for coordinator reports.

Solution S6, 25 December 2026, repaired in lane 251 after the lane 241
independent review, in lane 283 after the lane 272 re-review, in
lane 304 after the lane 299 re-review, in lane 328 after the
lane 321 re-review, in lane 372 after the lane 346 re-review, in
lane 390 after the lane 382 re-review, in lane 405 after the
lane 399 re-review, in lane 416 after the lane 413 re-review, in
lane 426 after the lane 424 re-review and in lane 431 after the
lane 429 re-review. A
report claim is not evidence. Words that claim an outcome need an
evidence pointer in the same sentence or stage entry: a link, a file
path, a named head or generation with an identifier, a receipt with a
number, or test output with counts. Stage fields stay separate, and
any affirmative stage value needs its own evidence, not only the word
yes. A lane claim forwarded without coordinator artefact verification
bound to that claim is flagged, never forwarded as fact. Quoting a
claim word as a predicate is still claiming it; only metalinguistic
discussion of a word, term, claim, label or ban is masked.

Wiring contract, not yet wired. The coordinator caller supplies
verified facts as a required mapping, explicitly empty only where no
artefact truth exists and named as such in the merge record, plus
exact codes where codes print. Channel builders include a generation
evidence pointer in built text or keep outcome words out. The
acceptance delivery draft argument is required on the coded delivery
path, refusing on findings before send, with the draft hash recorded
beside generation identity. Manifest decision: a coordinator-only
caller from the repo checkout stays out of the gate modules manifest
with that boundary named in the merge record; channel or acceptance
wiring joins import closure in the same change with a why sentence,
expected 51 core plus 342 closure, 393 unique names, recount by name
from the integrated tree, never force the remembered total.

Known limits, named plainly. The claim vocabulary is a named list of
common reporting outcome words and synonyms; it will never be complete.
After the central shapes added through lane 431, remaining synonyms
and wider rewordings, such as tests all came back green or all of
the tests came back green, are a named shape limit in this code and
in the merge record: the list does not chase synonyms forever, the
coordinator still verifies the draft against artefacts, and a pass
is never proof the report is true. Evidence shape is checked, evidence relevance and truth are
not: a path to an unrelated file passes shape, so verified facts
supplied by the caller carry the truth load through contradiction
checks. Shorthand coverage is a named token list.

This module reads report text only. It never edits the report, so exact
booking codes and load links stay byte for byte as written.
"""

import argparse
import json
import math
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
    "launched",
    "operational",
    "released",
    "available",
    "active",
    "enabled",
    "cleared",
    "verified",
    "confirmed",
    "integrated",
    "wired",
    "published",
    "validated",
)

# Possession, result and in-main state shapes, lane 328 after lane
# 321 showed ordinary assertions passing behind a negative stage
# start and standalone against false facts. Lane 372 added the
# ordinary synonyms lane 346 probed: landed or sitting on main,
# every test and checks all passed, board access for subscribers,
# codes with Peter and subscribers holding the board. Lane 390
# added the lane 382 synonyms: all or every checks green, test
# suite, suite all and gate passed, board accessible, subscribers
# access, board in use, codes in Peter hand, Peter holds codes,
# main contains the fix and part of main. Lane 405 added the
# lane 399 central synonyms: checks came back green, test, suite
# and gate green, everything and CI passed, members board access,
# subscribers have access, anyone with the link can view, codes
# sit with Peter, Peter got his codes, codes reached Peter, main
# has, includes or carries the fix and the fix reached main.
# Lane 416 added the last central shapes lane 413 named: tests
# came back green beside checks, and main already has, includes
# or carries beside main now. The fix is on main already matched
# the is on main arm and is proved in lane 416 tests. Lane 426
# added the ordinary grammar lane 424 named on those same shapes:
# optional the in all the tests or checks came back green, and
# optional branch in main branch has, includes, carries or
# contains the fix. Lane 431 made a hyphen between words in these
# multiword shapes read as a space in the shared matching below,
# so main-branch already has-the-fix and all-the-tests came-back
# green cannot pass by punctuation alone.
# After these central shapes, remaining synonyms are the named
# shape limit in the module docstring, never chased forever. One list
# feeds the standalone claim check, the stage clause check and the
# contradiction mapping, so the paths cannot drift. Shapes stay
# bound to board, codes, checks, tests, audience and main nouns:
# users have the draft record, a draft available to reviewers,
# codes with the booker pending journal and a report sitting in
# main chat stay clean. Tests passed on a named branch at a named
# head stays a scoped result, while checks passed on a named
# branch remains evidence-bound by the earlier design.
_STATE_CLAIM_PHRASES = (
    ("board possession",
     r"\b(?:users?|customers?|subscribers?|members?|peter)\s+"
     r"(?:have|has|received|got|hold|holds|now\s+have|now\s+has)\s+"
     r"(?:the\s+|their\s+|his\s+|her\s+)?board\b"
     r"|\bboard\s+(?:is\s+)?available\s+(?:to|for)\s+(?:the\s+)?"
     r"(?:public|subscribers?|members?|users?|customers?|everyone)\b"
     r"|\b(?:users?|customers?|subscribers?|members?|everyone|"
     r"everybody|anyone)\s+"
     r"can\s+(?:use|open|access|view)\s+(?:the\s+|this\s+)?board\b"
     r"|\banyone\s+with\s+(?:the\s+)?link\s+can\s+"
     r"(?:view|open|access|use)\s+(?:the\s+|this\s+)?board\b"
     r"|\b(?:subscribers?|members?|users?|customers?|everyone|"
     r"anyone)\s+(?:have|has)\s+access\s+to\s+(?:the\s+|this\s+)?"
     r"board\b"
     r"|\bboard\s+(?:is\s+)?accessible\s+(?:to|for)\s+(?:the\s+)?"
     r"(?:public|subscribers?|members?|users?|customers?|everyone)\b"
     r"|\bboard\s+is\s+in\s+use\s+by\s+(?:the\s+)?"
     r"(?:subscribers?|members?|users?|customers?|everyone|peter)\b"
     r"|\bboard\s+reached\s+(?:the\s+)?"
     r"(?:subscribers?|members?|users?|customers?|peter)\b"),
    ("code possession",
     r"\b(?:users?|customers?|subscribers?|members?|peter)\s+"
     r"(?:have|has|received|got|hold|holds|now\s+have|now\s+has)\s+"
     r"(?:the\s+|their\s+|his\s+|her\s+)?codes?\b"
     r"|\bcodes?\s+(?:is|are)\s+with\s+"
     r"(?:peter|users?|customers?|subscribers?|members?)\b"
     r"|\bcodes?\s+(?:sit|sits|sat)\s+with\s+"
     r"(?:peter|users?|customers?|subscribers?|members?)\b"
     r"|\bcodes?\s+reached\s+(?:the\s+)?"
     r"(?:peter|users?|customers?|subscribers?|members?)\b"
     r"|\bcodes?\s+(?:is|are)\s+in\s+peter['\u2019]s\s+hands?\b"
     r"|\bpeter\s+(?:is\s+)?holding\s+(?:the\s+)?codes?\b"),
    ("using the board",
     r"\b(?:users?|customers?|subscribers?)\s+(?:are\s+|is\s+)?"
     r"using\s+(?:it|the\s+board|this\s+board)\b"),
    ("checks passed",
     r"\b(?:every\s+|all\s+|the\s+)?checks?\s+(?:all\s+)?"
     r"(?:passed|pass)\b"
     r"|\b(?:every|all)\s+tests?\s+(?:all\s+)?(?:passed|pass)\b"
     r"(?!\s+on\s+(?:the\s+)?branch\b)"
     r"|\btests?\s+all\s+(?:passed|pass)\b"
     r"(?!\s+on\s+(?:the\s+)?branch\b)"
     r"|\bthe\s+tests?\s+(?:passed|pass)\b"
     r"(?!\s+on\s+(?:the\s+)?branch\b)"
     r"|\b(?:all|every)\s+checks?\s+(?:(?:are|is)\s+)?green\b"
     r"(?!\s+on\s+(?:the\s+)?branch\b)"
     r"|\b(?:all|every)\s+(?:the\s+)?(?:checks?|tests?)\s+"
     r"came\s+back\s+green\b"
     r"(?!\s+on\s+(?:the\s+)?branch\b)"
     r"|\bchecks?\s+(?:are|is)\s+all\s+green\b"
     r"(?!\s+on\s+(?:the\s+)?branch\b)"
     r"|\bevery\s+tests?\s+(?:is|are)\s+green\b"
     r"(?!\s+on\s+(?:the\s+)?branch\b)"
     r"|\b(?:the\s+)?(?:test\s+)?suite\s+(?:all\s+)?(?:passed|pass)\b"
     r"(?!\s+on\s+(?:the\s+)?branch\b)"
     r"|\b(?:the\s+)?(?:test\s+)?suite\s+(?:is\s+)?green\b"
     r"(?!\s+on\s+(?:the\s+)?branch\b)"
     r"|\b(?:the\s+|all\s+|every\s+)?gates?\s+(?:all\s+)?"
     r"(?:passed|pass)\b(?!\s+on\s+(?:the\s+)?branch\b)"
     r"|\b(?:the\s+|all\s+|every\s+)?gates?\s+(?:is|are)\s+green\b"
     r"(?!\s+on\s+(?:the\s+)?branch\b)"
     r"|\beverything\s+(?:passed|pass)\b"
     r"|\bci\s+(?:passed|pass|is\s+green)\b"
     r"(?!\s+on\s+(?:the\s+)?branch\b)"),
    ("result stands",
     r"\bresult\s+stands\b|\bstands\s+as\s+(?:proven|verified)\b"),
    ("in main",
     r"\b(?:sits|is|are|was|were|landed|now)\s+in\s+main\b"
     r"(?!\s+(?:chat|channel|thread)\b)|\bin\s+main\s+now\b"
     r"|\b(?:landed|sits|is|are|was|were|now)\s+on\s+(?:the\s+)?main"
     r"(?:\s+branch)?\b(?!\s+(?:chat|channel|thread)\b)"
     r"|\bmain\s+(?:branch\s+)?(?:(?:now|already)\s+)?"
     r"(?:contains|has|includes|carries)\s+"
     r"(?:the\s+|this\s+)?(?:fix|repair|change|patch|commit)\b"
     r"|\b(?:the\s+|this\s+)?(?:fix|repair|change|patch|commit)\s+"
     r"(?:has\s+)?reached\s+(?:the\s+)?main(?:\s+branch)?\b"
     r"(?!\s+(?:chat|channel|thread)\b)"
     r"|\bpart\s+of\s+(?:the\s+)?main(?:\s+branch)?\b"
     r"(?!\s+(?:chat|channel|thread)\b)"),
    ("open to the public",
     r"\bboard\s+is\s+open\s+to\s+(?:the\s+)?"
     r"(?:public|subscribers|users|customers)\b"
     r"|\bopen\s+to\s+(?:the\s+)?(?:public|subscribers)\b"),
    ("board is up", r"\bboard\s+is\s+up\b"),
    ("in subscribers hands",
     r"\bin\s+(?:subscribers?|users?|customers?)['\u2019]?\s+hands\b"),
)

# Lane 431: in the shared state shapes above, a hyphen joining
# words is the same separator as a space. Transforming the one
# list keeps the standalone, stage clause, disguised affirmation
# and contradiction paths in agreement.
_STATE_CLAIM_PHRASES = tuple(
    (label, pattern.replace(r"\s+", r"[\s-]+"))
    for label, pattern in _STATE_CLAIM_PHRASES
)

# Phrase claims: label, pattern. Ready for review or decision is a
# request for a person, not an outcome claim, so those forms are exempt
# only while no booking, sending, launch or delivery word follows
# later in the same sentence, lane 328: ready for review, then
# booking is a booking claim wearing review clothing.
# Working alone is ordinary lane activity, so only outcome shapes count.
# Green counts only where it claims a suite, test, gate or build result.
CLAIM_PHRASES = (
    ("in production", r"\bin production\b"),
    ("ready", r"\bready\b(?!\s+(?:for\s+(?:review|decision|a\s+tap|"
              r"your\s+(?:review|decision|tap|approval)|"
              r"peter\s+to\s+(?:review|decide|tap|approve))"
              r"(?![^.;]*\b(?:booking|sending|launch|delivery)\b)"
              r"|when\s+you))"),
    ("working", r"\b(?:is\s+working|working\s+(?:for|live|now|as\s+intended|end\s+to\s+end))\b"),
    ("green", r"\b(?:suite|tests?|gate|build)\b"
              r"(?![^.;]{0,30}?\bnot\s+(?:\w+\s+){0,3}green\b)"
              r"[^.;]{0,30}?\bgreen\b"
              r"|\bgreen\b[^.;]{0,30}?\b(?:suite|tests?|gate|build)\b"
              r"|\ball\s+green\b"),
    ("rolled out", r"\brolled[-\s]out\b"),
    ("in effect", r"\bin\s+effect\b"),
    ("all set", r"\ball\s+set\b"),
    ("used", r"\bused\s+(?:in|by|for)\s+(?:the\s+)?"
             r"(?:analysis|picks|selections|board)\b"
             r"|\b(?:fed|drove)\s+(?:the\s+)?"
             r"(?:analysis|picks|selections|board)\b"),
    ("serving users", r"\bserving\s+(?:users|customers|subscribers)\b"),
    ("switched on", r"\b(?:switched|turned)\s+on\b"),
    ("signup open", r"\b(?:signup|sign-up)\s+(?:is\s+)?open\b"
                    r"|\bopen\s+for\s+(?:signup|sign-up|new\s+users)\b"),
    ("double negative outcome",
     r"\b(?:not|never)\s+un(?:proven|fixed|resolved|done|completed?|"
     r"delivered|live|shipped|merged|deployed|launched|released|"
     r"published|validated|verified|confirmed|adopted|consumed|"
     r"integrated|wired|closed|sorted|handled|landed|sent|available|"
     r"active|enabled|cleared|operational|permanent)\b"),
) + _STATE_CLAIM_PHRASES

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

# Evidence shape, tightened in lanes 251, 283 and 304. A head or
# commit needs at least eight hexadecimal characters, a receipt needs
# a number, a generation needs a dated identifier or a hash-like part,
# and a bare document file name is not a pointer: a path, link or
# sandbox reference is. A branch needs a known prefix with a suffix
# carrying a run of four word or hyphen characters, so a sentence
# period never counts as the fourth character, lane 328, or a
# digit-bearing suffix, a date
# identifier needs a generation prefix or a hash-like suffix, and a
# bare field name is not a pointer at all: a structured field beside
# an artefact path passes through the path. One-letter branch
# suffixes, seven character invented heads and generation banana1
# are not pointers in any shape a coordinator would accept.
_EVIDENCE_RE = re.compile(
    r"(sandbox://\S+|https?://\S+"
    r"|(?:[\w.-]+/)+[\w.-]+\.(?:py|json|jsonl|md|html|log|txt)\b"
    r"|\b(?:head|commit)\s+`?[0-9a-f]{8,40}\b"
    r"|\bbranch\s+(?:(?:fix|feat|feature|chore|docs|refactor|test|hotfix|release)"
    r"/[\w./-]*[\w-]{4}[\w./-]*|[\w.-]+/[\w./-]*\d[\w./-]*)"
    r"|\bgeneration\s+`?(?:\d{4}-\d{2}-\d{2}-[\w-]*\d[\w-]*"
    r"|[\w-]*[0-9a-f]{8,}[\w-]*)"
    r"|\breceipt\b[^.;]{0,24}?\b(?:message\s+)?\d[\w-]*\b"
    r"|\bmessage\s+\d+\b"
    r"|\b(?:hash|sha-?256)\s+`?[0-9a-f]{8,64}\b"
    r"|\b\d{4}-\d{2}-\d{2}-(?:main|early|board|generation)-[\w-]*\d[\w-]*\b"
    r"|\b\d{4}-\d{2}-\d{2}-[\w-]*[0-9a-f]{6,}[\w-]*\b"
    r"|\b\d+\s+(?:tests?\s+)?(?:passed|pass|ok)\b)",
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
    ("built", "shipped"),
    ("merged", "in production"),
)

# Shorthand token, expansion, case-insensitive flag. Tokens that are not
# ordinary words match in any case. FT, HT and QA stay case sensitive so
# ordinary lowercase words are not flagged.
_SHORTHAND = {
    "NPxG": ("non-penalty expected goals", True),
    "PSxG": ("post-shot expected goals", True),
    "xGA": ("expected goals against", True),
    "xA": ("expected assists", True),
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
    r"(?:\bnot\s+(?:yet\s+|fully\s+|currently\s+|in\s+any\s+(?:way|sense)\s+)?"
    r"(?:been\s+|being\s+)?"
    r"|\bnever\s+(?:been\s+)?"
    r"|\bno\s+longer\s+"
    r"|\bno\s+"
    r"|\b(?:nothing|none)\s+(?:was\s+|were\s+)?"
    r"|\b(?:isn|aren|wasn|weren|hasn|haven|hadn|doesn|don|can|couldn|won|wouldn)'t\s+"
    r"(?:been\s+|being\s+)?"
    r"|\bcannot\s+"
    r"|\bwithout\s+being\s+"
    r"|\byet\s+to\s+be\s+"
    r"|\bstill\s+not\s+(?:been\s+|being\s+)?"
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
    """Blank metalinguistic quoted spans and the-word mentions.

    Discussing a claim word is not claiming it, but quoting it as a
    predicate is claiming it. Lane 304 narrowed this after lane 299
    showed nearby talk words masking a quoted predicate. Lane 328
    narrowed it again after lane 321 showed a talk word directly
    before the span masking an applied predicate: the term "live"
    applies to the board and the word live describes the board both
    stay visible. Lane 372 narrowed it once more after lane 346
    showed the talk predicate shielding what followed it: the term
    "live" is a word that applies to the board, and the label
    "delivered" is a claim word for Peter receiving codes, both
    stay visible. Lane 390 judged the whole remainder after lane
    382 showed attached to the board, in today's board, on Peter
    phone, board serves subscribers, beside codes in Peter hand
    and governing today's board slipping through a verb list.
    Lane 405 added this product own places and audience after
    lane 399 showed the WhatsApp thread, visible in the app, on
    the website, true of the service, became true, for members,
    matches reality, in his inbox and after this morning send
    slipping through. A
    span is masked only where the text after the span is a talk
    predicate, needs evidence, is banned, is a claim word, must
    not appear and their kin, and the whole remainder after that
    predicate carries no applied board, codes, audience, Peter,
    phone, hand, WhatsApp, app, website, service, members, inbox
    or release wording, no truth or reality applied wording and
    no applied location, service, possession or governing verb.
    Channel reports as a
    discussion place is stripped first, so banned in board
    reports and banned in WhatsApp reports still mask, while
    banned in reports while the board
    serves subscribers stays visible. Genuine discussion ending
    in needs evidence, must not appear, is a claim word or is
    banned still masks. The
    unquoted the-word mention follows the same rule. Evidence
    checks still read the original sentence.
    """
    talk_predicate = re.compile(
        r"\s+(?:(?:is|was)\s+(?:a|the)\s+"
        r"(?:claim|word|term|label|phrase)(?:\s+word)?\b"
        r"|needs\s+(?:an\s+)?evidence\b"
        r"|is\s+banned\b"
        r"|must\s+not\s+(?:appear|be\s+used)\b)",
        re.IGNORECASE,
    )
    applied_remainder = re.compile(
        r"\b(?:applies|applying|describes|describing|fits|fitting|"
        r"refers|referring|receiving|received|holds?|has|have|using|"
        r"use|uses|open|opens|reach|reaches|reached|get|gets|getting|"
        r"attached|governing|governs|serves|serving|printed|shown|"
        r"displayed|stamped|carried|sits|sitting|placed|written|"
        r"visible|matches|matching|became|true|send|sent)\b"
        r"|\b(?:board|codes?|subscribers?|members?|users?|customers?|"
        r"peter|phone|hands?|public|everyone|everybody|anyone|"
        r"production|signup|sign-up|release|whatsapp|telegram|app|"
        r"website|service|inbox|thread|reality)\b",
        re.IGNORECASE,
    )

    def _talk_mention(after):
        match = talk_predicate.match(after)
        if not match:
            return False
        remainder = re.split(r"[.!?\n]", after[match.end():], maxsplit=1)[0]
        # Channel reports names the discussion place, not the
        # board or the channel itself. Strip that phrase, then
        # judge what remains whole.
        remainder = re.sub(
            r"\b(?:board|whatsapp|telegram|channel|app|website|"
            r"service)\s+reports?\b|\breports?\b", " ", remainder,
            flags=re.IGNORECASE)
        return not applied_remainder.search(remainder)

    chars = list(sentence)
    patterns = (
        r'"[^"]*"',
        "\u201c[^\u201d]*\u201d",
        r"`[^`]*`",
        r"(?<![\w])'[^']{1,60}'(?![\w])",
    )
    for pattern in patterns:
        for match in re.finditer(pattern, sentence):
            if not _talk_mention(sentence[match.end():]):
                continue
            for index in range(match.start(), match.end()):
                chars[index] = " "
    masked = "".join(chars)

    def _mask_mention(match):
        if _talk_mention(masked[match.end():]):
            return match.group(1) + " " * len(match.group(2))
        return match.group(0)

    masked = re.sub(
        r"\b(the\s+(?:word|term|label|phrase|claim)\s+)(\w+)",
        _mask_mention,
        masked,
        flags=re.IGNORECASE,
    )
    return masked


def _claim_is_negated(sentence, match_start):
    window = sentence[max(0, match_start - 48):match_start]
    return bool(_NEGATION_BEFORE_RE.search(window))


def _affirmative_matches(sentence, pattern):
    masked = _mask_quoted(sentence)
    for match in re.finditer(pattern, masked, re.IGNORECASE):
        after = masked[match.end():match.end() + 16]
        if re.match(r"\s*:\s*(no|not|never|nothing|none|zero|held|blocked|"
                    r"pending|missing|absent|unknown|unproven|false)\b",
                    after, re.IGNORECASE):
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


# Affirmative state shapes that cannot hide behind a negative stage
# start. Lane 299 probes: Live: no longer pending, users have the
# board. Proven: not merely claimed, the result stands. Lane 321
# widened the class: subscribers using it, Peter has the codes,
# every check passed, it sits in main. The shapes are the shared
# _STATE_CLAIM_PHRASES list, judged negation-aware, so users do not
# have the board and it is not in main stay honest negatives.
_DISGUISED_AFFIRMATION_PATTERN = "|".join(
    pattern for _label, pattern in _STATE_CLAIM_PHRASES)


def _disguised_affirmation(segment):
    return any(True for _ in _affirmative_matches(
        segment, _DISGUISED_AFFIRMATION_PATTERN))


def _clause_asserts(clause):
    lowered = clause.strip().lower()
    if not lowered:
        return False
    if _disguised_affirmation(clause):
        return True
    for start in _NEGATIVE_STAGE_STARTS:
        if lowered == start or lowered.startswith(start + " ") \
                or lowered.startswith(start + ","):
            return False
    labels = set(_claimed_labels(clause)) - {"verified", "confirmed"}
    return bool(labels)


def _stage_polarity(segment):
    value = segment.strip().lower().strip("*_` ").rstrip(".;")
    if not value:
        return "unknown"
    for start in _NEGATIVE_STAGE_STARTS:
        if value == start or value.startswith(start + " ") or value.startswith(start + ","):
            # A negative start counts only when the whole entry stays
            # negative. A later clause asserting a state makes the
            # entry affirmative, so evidence and contradiction checks
            # see it. Honest reasons stay negative: Live: no, merged
            # locally only, not deployed.
            clauses = re.split(r"[,;]", segment)
            if any(_clause_asserts(clause) for clause in clauses[1:]):
                return "affirmative"
            if _disguised_affirmation(segment):
                return "affirmative"
            return "negative"
    return "affirmative"


def _short_repr(value):
    """Bounded repr for refusal messages.

    Lane 2641: printing a huge integer in full breaks on the
    integer digit limit, so the refusal itself crashed unnamed.
    A value too large to print is named by type, never echoed.
    """
    try:
        text = repr(value)
    except ValueError:
        return "<" + type(value).__name__ + " too large to print>"
    if len(text) > 60:
        return text[:57] + "..."
    return text


def _validate_facts(facts):
    """Refuse mistyped facts by name instead of reading them as no truth.

    Lane 299: facts live as the string "false" or as zero passed a
    live claim with no contradiction, because the check is identity
    with False and a JSON facts file can carry either shape by
    mistake. Booleans for merged, live, delivered and proven, a number for
    expected goals consumed, strings or null for the named states.
    """
    if not isinstance(facts, dict):
        raise ValueError("facts must be a mapping of verified artefact "
                         "truth, got " + type(facts).__name__)
    for key in ("merged", "live", "delivered", "proven"):
        if key in facts and not isinstance(facts[key], bool):
            raise ValueError(
                "facts['" + key + "'] must be a boolean true or false, "
                "got " + _short_repr(facts[key]) + "; a mistyped fact is refused "
                "by name, never read as no truth")
    if "expected_goals_consumed" in facts:
        value = facts["expected_goals_consumed"]
        if isinstance(value, bool) or not isinstance(value, (int, float)) \
                or (isinstance(value, float)
                    and not math.isfinite(value)) or value < 0:
            raise ValueError(
                "facts['expected_goals_consumed'] must be a finite number "
                "at or above zero, got "
                + _short_repr(value) + "; a mistyped fact is refused by name")
    for key in ("merged_scope", "oracle_views"):
        if key in facts and facts[key] is not None \
                and not isinstance(facts[key], str):
            raise ValueError(
                "facts['" + key + "'] must be a string state or null, got "
                + _short_repr(facts[key]))
    if "three_odds_manifest" in facts:
        value = facts["three_odds_manifest"]
        if value is not None and not isinstance(value, str):
            raise ValueError(
                "facts['three_odds_manifest'] must be a string state or "
                "null, got " + _short_repr(value))


def lint_report(text, facts=None, expected_codes=None, profile="coordinator"):
    """Return {"ok": bool, "findings": [...]} for one report text.

    facts carries artefact truth the coordinator already verified, for
    contradiction checks. Known keys: three_odds_manifest, merged_scope,
    oracle_views, expected_goals_consumed, merged, live, delivered, proven.
    expected_codes lists exact booking codes that must appear byte for
    byte as whole tokens. Profile coordinator requires the six stage
    fields. Profile channel is for delivery messages, which carry no
    stage fields: claim, shorthand, dash, exact code, lane claim and
    contradiction checks stay on, stage checks stay off.
    """
    if profile not in ("coordinator", "channel"):
        raise ValueError("profile must be coordinator or channel")
    facts = facts or {}
    _validate_facts(facts)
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

    def _is_verification(candidate):
        return bool(
            re.search(r"\b(coordinator\s+verified|verified\s+the\s+artefact|recounted|"
                      r"reproduced|read\s+the\s+artefact|checked\s+the\s+artefact)\b",
                      candidate.lower()) and _has_evidence(candidate))

    verification_sentences = [candidate for candidate in sentences
                              if _is_verification(candidate)]

    # Smoothing is judged per sentence and across adjacent lines where
    # the first line carries no sentence end, so merged into main on
    # one line and live for everyone on the next still flags. Stage
    # label lines stay exempt through the colon guard in the pattern.
    smoothing_segments = list(sentences)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for first_line, second_line in zip(lines, lines[1:]):
        if not first_line.endswith((".", "!", "?")):
            smoothing_segments.append(first_line + "; " + second_line)
    for segment in smoothing_segments:
        masked_segment = _mask_quoted(segment)
        for first, second in _SMOOTHING_PAIRS:
            pattern = (
                r"\b" + first + r"\b(?!\s*:)[^.;]{0,40}?"
                r"(?:,|;|-|\b(?:and|so|therefore|thus)\b|/)"
                r"[^.;]{0,24}?\b" + second + r"\b(?!\s*:)"
            )
            match = re.search(pattern, masked_segment, re.IGNORECASE)
            second_negated = False
            if match:
                second_at = masked_segment.lower().rfind(
                    second, match.start(), match.end())
                second_negated = second_at >= 0 and _claim_is_negated(
                    masked_segment, second_at)
            if match and not second_negated \
                    and not _claim_is_negated(masked_segment, match.start()):
                findings.append(_finding(
                    "STAGE_SMOOTHING",
                    "'" + first + "' does not prove '" + second + "'. "
                    "State each stage separately with its own evidence.",
                    segment,
                ))

    for sentence in sentences:
        lower = sentence.lower()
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
            # The escape binds per claimed label, lane 304 after lane
            # 299: every claimed label must be named in a verification
            # clause beside its evidence. Naming live escapes live
            # only, never a delivered claim riding beside it, and a
            # same-sentence verification naming no label escapes
            # nothing. Labels are read from the verification clause
            # itself, from the verification phrase onward, so the lane
            # claim earlier in the same sentence cannot name itself.
            # The lane sentence still needs its own evidence below.
            claim_subjects = set(claimed) - {"verified", "confirmed"}

            def _verification_named_labels(candidate):
                match = re.search(
                    r"\b(coordinator\s+verified|verified\s+the\s+artefact|"
                    r"recounted|reproduced|read\s+the\s+artefact|"
                    r"checked\s+the\s+artefact)\b",
                    candidate.lower())
                clause = candidate[match.start():] if match else candidate
                # A label named just before the verification phrase in
                # its own sentence, live stage checked beside the
                # artefact path, still counts for that sentence.
                if candidate != sentence:
                    clause = candidate
                return set(_claimed_labels(clause)) - {"verified", "confirmed"}

            named = set()
            for candidate in verification_sentences:
                named |= _verification_named_labels(candidate)
            escape = bool(claim_subjects) and claim_subjects <= named
            if claimed and not escape:
                findings.append(_finding(
                    "LANE_CLAIM_UNVERIFIED",
                    "Lane claim forwarded as fact for: " + ", ".join(sorted(set(claimed)))
                    + ". Coordinator verifies the artefact for this claim and "
                    "attaches evidence, or reports it as an unverified lane claim.",
                    sentence,
                ))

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
            token_re = r"(?<!\w)" + re.escape(token) + r"\+?(?!\w)"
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
        def _three_odds_progress(candidate, context=False):
            lowered = candidate.lower()
            if not re.search(r"\b3\s+odds\b", lowered):
                # A slip progress sentence anywhere after a 3 odds
                # sentence in the same report carries the claim by
                # context, pronoun continuation included, unless it
                # names the discrepancy itself.
                if re.search(r"\b(discrepancy|stale|mismatch)\b", lowered):
                    return False
                return bool(context and re.search(
                    r"\b(rebuilt|filled|fixed|available|ready|populated)\b"
                    r"[^.]{0,40}?\bslip\b"
                    r"|\bslip\b[^.]{0,40}?\b(rebuilt|filled|fixed|available|"
                    r"ready|populated)\b"
                    r"|\bcarries\b[^.]{0,40}?\b(?:legs?|selections?)\b"
                    r"|\b(?:holds|contains|has)(?!\s+(?:no|not|never|zero|"
                    r"none)\b)[^.]{0,40}?\b(?:legs?|selections?|code)\b"
                    r"|\btotalling\s+\d|\btotaling\s+\d", lowered))
            return bool(
                re.search(r"\b(rebuilt|filled|fixed|ready|complete|done|resolved|"
                          r"closed|working|available|launched|operational|live|"
                          r"delivered|present|populated)\b", lowered)
                or re.search(r"\blegs?\s+combined\b|\bcombined\s+(?:to\s+)?\d", lowered)
                or re.search(r"\bcarries\b[^.]{0,40}?\b(?:legs?|selections?)\b"
                             r"|\b(?:holds|contains|has)(?!\s+(?:no|not|"
                             r"never|zero|none)\b)[^.]{0,40}?"
                             r"\b(?:legs?|selections?|code)\b"
                             r"|\btotalling\s+\d|\btotaling\s+\d"
                             r"|\bis\s+back\b", lowered)
                or re.search(r"\bslip\s+code\b|\bcode\s+is\s+present\b", lowered)
                or (re.search(r"\b(signup|sign-up|free\s+trial|new\s+users?)\b", lowered)
                    and re.search(r"\b(available|present|ready|code|legs?|combined|"
                                  r"filled|back)\b", lowered))
            )

        def _three_odds_action_progress(candidate):
            # A discrepancy sentence carrying a completion action word
            # is progress wearing discrepancy clothing: the 3 odds
            # slip was rebuilt, manifest null discrepancy at a path.
            # Descriptive state naming stays honest discrepancy: slip
            # carries four legs while the manifest value is null, a
            # stale artefact discrepancy named for repair.
            return bool(re.search(
                r"\b(rebuilt|fixed|populated|ready|available|launched|"
                r"operational|delivered)\b|\bis\s+back\b",
                candidate.lower()))

        def _three_odds_discrepancy(candidate):
            lowered = candidate.lower()
            return bool(
                re.search(r"\b3\s+odds\b", lowered)
                and re.search(r"\bmanifest\b", lowered)
                and re.search(r"\b(null|empty)\b", lowered)
                and re.search(r"\b(discrepancy|stale|mismatch)\b", lowered)
                and _has_evidence(candidate)
            )

        discrepancy_sentences = [candidate for candidate in sentences
                                 if _three_odds_discrepancy(candidate)]
        later_progress = []
        seen_three_odds = False
        for candidate in sentences:
            if (_three_odds_progress(candidate, context=seen_three_odds)
                    and (candidate not in discrepancy_sentences
                         or _three_odds_action_progress(candidate))):
                later_progress.append(candidate)
            if re.search(r"\b3\s+odds\b", candidate.lower()):
                seen_three_odds = True
        if later_progress:
            findings.append(_finding(
                "CONTRADICTION_MANIFEST_NULL",
                "Report claims 3 odds progress while the verified manifest "
                "value is null or empty. Name the artefact discrepancy as "
                "the conclusion, with the artefact path in that sentence "
                "and no later progress claim, instead of reporting the "
                "rebuilt claim.",
            ))
    def _any_claim(words):
        return any(_affirmative_claim(text, word) for word in words)

    # State shapes contradict the matching false fact, lane 328.
    # Board possession and using the board claim live and delivered.
    # Code possession claims delivered. Checks passed and result
    # stands claim proven. In main claims merged only, never live:
    # lane 416 gave it the merged contradiction lane 413 named, so
    # evidence alone cannot carry main already has the fix or the
    # fix is on main past a merged false fact, and a negative
    # Merged entry carrying an in-main shape contradicts itself
    # in its own words.
    _state_patterns = dict(_STATE_CLAIM_PHRASES)

    def _state_claim(labels):
        return any(
            any(True for _ in _affirmative_matches(
                text, _state_patterns[label]))
            for label in labels)

    # A disguised affirmative stage entry, negative start with an
    # asserting later clause, is a claim for contradiction purposes
    # even where the label match itself is skipped as a stage label.
    stage_claims = {}
    for field, segments in _stage_entries(text).items():
        stage_claims[field] = any(
            _stage_polarity(segment) == "affirmative"
            and re.search(r"[,;]", segment)
            and any(_clause_asserts(clause)
                    for clause in re.split(r"[,;]", segment)[1:])
            for segment in segments)
    live_claim = (_any_claim(("live", "deployed", "launched", "operational",
                              "released"))
                  or stage_claims.get("live", False)
                  or _state_claim(("board possession", "using the board",
                                   "open to the public", "board is up",
                                   "in subscribers hands"))
                  or any(True for _ in _affirmative_matches(
                      text, r"\bin production\b|\brolled[-\s]out\b"
                            r"|\bserving\s+(?:users|customers|subscribers)\b"
                            r"|\b(?:switched|turned)\s+on\b"
                            r"|\b(?:signup|sign-up)\s+(?:is\s+)?open\b"
                            r"|\bopen\s+for\s+(?:signup|sign-up|new\s+users)\b"
                            r"|\b(?:not|never)\s+un(?:live|deployed|"
                            r"launched|released|operational)\b")))
    if facts.get("merged_scope") == "local" and live_claim:
        findings.append(_finding(
            "CONTRADICTION_LOCAL_NOT_LIVE",
            "Verified merge scope is local only, so a live claim contradicts "
            "the artefact. Merged locally is not live.",
        ))
    if facts.get("oracle_views") == "present_not_consumed" and _any_claim(
            ("adopted", "integrated", "wired")):
        findings.append(_finding(
            "CONTRADICTION_PRESENT_NOT_ADOPTED",
            "Verified state is present and not consumed, so an adopted claim "
            "contradicts the artefact. Present is not adopted.",
        ))
    used_claim = any(True for _ in _affirmative_matches(
        text, r"\bused\s+(?:in|by|for)\s+(?:the\s+)?"
              r"(?:analysis|picks|selections|board)\b"
              r"|\b(?:fed|drove)\s+(?:the\s+)?"
              r"(?:analysis|picks|selections|board)\b"))
    if facts.get("expected_goals_consumed") == 0 and (
            _affirmative_claim(text, "consumed") or used_claim):
        findings.append(_finding(
            "CONTRADICTION_ZERO_CONSUMED",
            "Verified expected goals consumption is zero, so a consumed claim "
            "contradicts the artefact. Acquired or answered is not consumed.",
        ))
    # Verified and confirmed count as proven only in outcome position,
    # so coordinator verified the artefact stays an action, not a claim
    # that the work is proven.
    proven_synonym = any(True for _ in _affirmative_matches(
        text, r"\b(?:result|board|issue|work|fix|it|this)\b[^.;]{0,24}?"
              r"\b(?:verified|confirmed)\b"
              r"|\b(?:is|are|was|were)\s+(?:verified|confirmed)\b"))
    synonym_claims = {
        "merged": _state_claim(("in main",)),
        "live": live_claim,
        "delivered": (_any_claim(("delivered", "shipped", "sent",
                                   "published"))
                      or stage_claims.get("delivered", False)
                      or _state_claim(("board possession",
                                       "code possession",
                                       "using the board",
                                       "in subscribers hands"))
                      or any(True for _ in _affirmative_matches(
                          text, r"\b(?:not|never)\s+un(?:delivered|"
                                r"shipped|sent|published)\b"))),
        "proven": (_affirmative_claim(text, "proven") or proven_synonym
                   or _affirmative_claim(text, "validated")
                   or stage_claims.get("proven", False)
                   or _state_claim(("checks passed", "result stands"))
                   or any(True for _ in _affirmative_matches(
                       text, r"\b(?:not|never)\s+un(?:proven|validated|"
                             r"verified|confirmed)\b"))),
    }
    for key, code in (("merged", "CONTRADICTION_NOT_MERGED"),
                      ("live", "CONTRADICTION_NOT_LIVE"),
                      ("delivered", "CONTRADICTION_NOT_DELIVERED"),
                      ("proven", "CONTRADICTION_NOT_PROVEN")):
        if facts.get(key) is False and synonym_claims[key]:
            findings.append(_finding(
                code,
                "Verified artefact state says " + key + " is false, so the "
                "report claim contradicts the artefact.",
            ))

    # A negative Merged entry carrying an in-main shape contradicts
    # itself, lane 416. Evidence in the entry does not cure it. The
    # merged false fact path above already names the same refusal,
    # so this fires only where no such fact was supplied.
    if facts.get("merged") is not False:
        for segment in _stage_entries(text).get("merged", []):
            value = segment.strip().lower().strip("*_` ")
            negative_start = any(
                value == start or value.startswith(start + " ")
                or value.startswith(start + ",")
                for start in _NEGATIVE_STAGE_STARTS)
            if negative_start and any(True for _ in _affirmative_matches(
                    segment, _state_patterns["in main"])):
                findings.append(_finding(
                    "CONTRADICTION_NOT_MERGED",
                    "Merged stage entry starts negative and then claims "
                    "the fix is in main. One stage, one value: state "
                    "merged with its own evidence, or state no with "
                    "the reason and no in-main claim.",
                    "merged: " + segment,
                ))

    for code in expected_codes or []:
        token_re = r"(?<![A-Za-z0-9_-])" + re.escape(code) + r"(?![A-Za-z0-9_-])"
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
    Facts is a required mapping at this boundary: pass an explicitly
    empty mapping only where no artefact truth exists, and name that
    in the merge record, because optional facts plus a verification
    sentence was the escape hole. Channel builders use lint_report
    with profile channel instead, include a generation evidence
    pointer in built text or keep outcome words out, and the
    acceptance delivery draft argument is required on the coded
    delivery path with the draft hash beside generation identity.
    """
    if facts is None:
        raise ValueError(
            "facts mapping is required for a coordinator draft; pass an "
            "explicitly empty mapping only where no artefact truth exists")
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
    if args.profile == "coordinator" and args.facts_json is None:
        parser.error("--facts-json is required for the coordinator profile; "
                     "pass {} only where no artefact truth exists")
    try:
        facts = json.loads(args.facts_json) if args.facts_json else None
    except (ValueError, RecursionError) as error:
        # Lane 2641: malformed facts, including an integer past the
        # digit limit, refuse by name with exit 2, never a traceback.
        parser.error("--facts-json refused: "
                     + " ".join(str(error).split())[:200])
    try:
        result = lint_report(text, facts=facts, expected_codes=args.code,
                             profile=args.profile)
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
