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

Wiring contract. The reporting caller is
coordinator_report_gate.py in this segment: the coordinator writes a
draft and a facts JSON file holding verified artefact truth, runs the
gate once before sending, and sends only on a pass. Facts is a
required mapping at that boundary, explicitly empty only where no
artefact truth exists and named as such in the merge record, plus
exact codes where codes print. Channel builders include a generation
evidence pointer in built text or keep outcome words out. The
acceptance delivery draft argument is required on the coded delivery
path, refusing on findings before send, with the draft hash recorded
beside generation identity. Manifest boundary: this checker and its
gate caller are coordinator-only reporting tools run from the repo
checkout, so both files stay out of the gate modules manifest and
the manifest diff for this segment is zero against the current
union of 404 names. Channel or acceptance wiring joins import
closure in the same change with a why sentence, and the manifest
gets a recount by name from the integrated tree at the slot, never
forcing the remembered total.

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
import functools
import json
import math
import os
import re
import stat
import sys
import unicodedata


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
# codes with the recipient and subscribers holding the board. Lane 390
# added the lane 382 synonyms: all or every checks green, test
# suite, suite all and gate passed, board accessible, subscribers
# access, board in use, codes in the recipient hand, the
# recipient holds codes,
# main contains the fix and part of main. Lane 405 added the
# lane 399 central synonyms: checks came back green, test, suite
# and gate green, everything and CI passed, members board access,
# subscribers have access, anyone with the link can view, codes
# sit with the recipient, the recipient got the codes, codes
# reached the recipient, main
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
     r"\b(?:users?|customers?|subscribers?|members?|owner|recipient)\s+"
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
     r"(?:subscribers?|members?|users?|customers?|everyone|owner|recipient)\b"
     r"|\bboard\s+reached\s+(?:the\s+)?"
     r"(?:subscribers?|members?|users?|customers?|owner|recipient)\b"),
    ("code possession",
     r"\b(?:users?|customers?|subscribers?|members?|owner|recipient)\s+"
     r"(?:have|has|received|got|hold|holds|now\s+have|now\s+has)\s+"
     r"(?:the\s+|their\s+|his\s+|her\s+)?codes?\b"
     r"|\bcodes?\s+(?:is|are)\s+with\s+"
     r"(?:the\s+)?(?:owner|recipient|users?|customers?|subscribers?|members?)\b"
     r"|\bcodes?\s+(?:sit|sits|sat)\s+with\s+"
     r"(?:the\s+)?(?:owner|recipient|users?|customers?|subscribers?|members?)\b"
     r"|\bcodes?\s+reached\s+(?:the\s+)?"
     r"(?:the\s+)?(?:owner|recipient|users?|customers?|subscribers?|members?)\b"
     r"|\bcodes?\s+(?:is|are)\s+in\s+(?:the\s+)?(?:owner|recipient)['\u2019]s\s+hands?\b"
     r"|\b(?:owner|recipient)\s+(?:is\s+)?holding\s+(?:the\s+)?codes?\b"),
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
              r"(?:the\s+)?(?:owner|recipient)\s+to\s+(?:review|decide|tap|approve))"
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
    # Lane 5364, root 6: dash lookalikes outside the original five
    # passed the same way a reader sees a dash. The hyphen-minus
    # character stays lawful punctuation and is not listed.
    "\u2010": "unicode hyphen",
    "\u2011": "non-breaking hyphen",
    "\u2043": "hyphen bullet",
    "\u2053": "swung dash",
    "\u2e3a": "two-em dash",
    "\u2e3b": "three-em dash",
    "\ufe58": "small em dash",
    "\ufe63": "small hyphen-minus",
    "\uff0d": "fullwidth hyphen-minus",
    "\u1806": "Mongolian hyphen",
    # Lane 5415, blocker 5: double oblique hyphen, double low
    # line, overline, fullwidth low line and the macron shapes
    # read as a dash to a reader and passed the list above.
    "\u2e17": "double oblique hyphen",
    "\u2017": "double low line",
    "\u203e": "overline",
    "\uff3f": "fullwidth low line",
    "\u00af": "macron",
    "\u02c9": "modifier macron",
    # Lane 5429, lane 5426 blocker 3 and lane 5401 blocker 1:
    # low macron, wave and wavy dash, fullwidth tilde, the low
    # quote shapes, Armenian hyphen, Hebrew maqaf, heavy minus
    # and fullwidth macron read as a dash or low line to a
    # reader and passed the list above. This is a named list,
    # never every dash-like shape in unicode; a shape outside
    # the list is a named limit, and the hyphen-minus character
    # stays lawful punctuation.
    "\u02cd": "modifier low macron",
    "\u301c": "wave dash",
    "\u3030": "wavy dash",
    "\uff5e": "fullwidth tilde",
    "\u201e": "double low quote",
    "\u201a": "single low quote",
    "\u058a": "Armenian hyphen",
    "\u05be": "Hebrew maqaf",
    "\u2796": "heavy minus",
    "\uffe3": "fullwidth macron",
    "\u02dc": "small tilde",
    "\ufe74": "small tilde form",
    "\u203f": "undertie",
    "\u2040": "character tie",
    "\u201b": "single high reversed quote",
    "\u201f": "double high reversed quote",
}

# Lane 5364 bounds, shared by the direct checker and its command
# line interface so the second surface cannot outrun the gate.
MAX_FINDINGS = 100
MAX_CODES = 50
MAX_CODE_CHARS = 128
MAX_DRAFT_BYTES = 1024 * 1024
MAX_FACTS_BYTES = 64 * 1024

# Lane 5364, root 6: lookalike letters a reader reads as Latin.
# Fullwidth and compatibility shapes fold through NFKC below; these
# Cyrillic, Greek and small-capital shapes do not, so they map by
# name into the scan copy. The original text is never edited.
_HOMOGLYPHS = {
    "\u0430": "a", "\u0435": "e", "\u043e": "o", "\u0440": "p",
    "\u0441": "c", "\u0445": "x", "\u0443": "y", "\u0456": "i",
    "\u0458": "j", "\u0455": "s", "\u04bb": "h", "\u0501": "d",
    "\u0410": "A", "\u0412": "B", "\u0415": "E", "\u041a": "K",
    "\u041c": "M", "\u041d": "H", "\u041e": "O", "\u0420": "P",
    "\u0421": "C", "\u0422": "T", "\u0425": "X", "\u0405": "S",
    "\u0406": "I", "\u0408": "J",
    "\u03b1": "a", "\u03b5": "e", "\u03b9": "i", "\u03ba": "k",
    "\u03bd": "v", "\u03bf": "o", "\u03c1": "p", "\u03c4": "t",
    "\u03c5": "u", "\u03c7": "x", "\u03c9": "w",
    "\u0391": "A", "\u0392": "B", "\u0395": "E", "\u0397": "H",
    "\u0399": "I", "\u039a": "K", "\u039c": "M", "\u039d": "N",
    "\u039f": "O", "\u03a1": "P", "\u03a4": "T", "\u03a7": "X",
    "\u0396": "Z",
    "\u1d00": "A", "\u0299": "B", "\u1d04": "C", "\u1d05": "D",
    "\u1d07": "E", "\u0493": "F", "\u0262": "G", "\u029c": "H",
    "\u026a": "I", "\u1d0a": "J", "\u1d0b": "K", "\u029f": "L",
    "\u1d0d": "M", "\u0274": "N", "\u1d0f": "O", "\u1d18": "P",
    "\u0280": "R", "\u1d1b": "T", "\u1d1c": "U", "\u1d20": "V",
    "\u1d21": "W", "\u028f": "Y", "\u1d22": "Z",
    "\u0251": "a", "\u0269": "i", "\u0282": "s",
}


# Translate tables for the scan copy, lane 5364 root 9. One C
# level pass replaces the per character Python loop, so a near
# 1 megabyte draft normalises inside its byte cap.
_SCAN_TRANSLATE = {
    ord(char): "\u2014" for char in _BANNED_DASHES}
_SCAN_TRANSLATE.update(
    {ord(char): replacement
     for char, replacement in _HOMOGLYPHS.items()})
# Lane 5415, blocker 1: the complete default ignorable class,
# one list serving the scan copy deletion below and the hostile
# format refusal further down, so the two paths cannot drift.
# Khmer inherent, Hangul and halfwidth fillers, the Mongolian
# variation selector and the specials block were missing, and a
# claim word split by any of them passed both paths.
_IGNORABLE_RANGES = (
    (0x00AD, 0x00AD), (0x034F, 0x034F), (0x0600, 0x0605),
    (0x061C, 0x061C), (0x06DD, 0x06DD), (0x070F, 0x070F),
    (0x0890, 0x0891), (0x08E2, 0x08E2), (0x115F, 0x1160),
    (0x17B4, 0x17B5), (0x180B, 0x180F),
    (0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x206F),
    (0x3164, 0x3164), (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF),
    (0xFFA0, 0xFFA0), (0xFFF0, 0xFFFB), (0x110BD, 0x110BD),
    (0x110CD, 0x110CD),
    (0x13430, 0x13438), (0x1BCA0, 0x1BCA3), (0x1D173, 0x1D17A),
    (0xE0001, 0xE0001), (0xE0020, 0xE007F), (0xE0100, 0xE01EF),
)
_IGNORABLE_CODES = frozenset(
    code
    for first, last in _IGNORABLE_RANGES
    for code in range(first, last + 1))
_IGNORABLE_DELETE = {
    code: None
    for first, last in _IGNORABLE_RANGES
    for code in range(first, last + 1)}
# Braille blank and object replacement are not default ignorable,
# but each renders as blank or placeholder space, so a claim word
# split by either reads whole to a reader. The scan copy joins
# across them and the format refusal below names them.
# Lane 5429, lane 5426 blocker 1: the replacement character and
# the noncharacters beside object replacement split a claim word
# the same way and joined a code token clean, so the same blank
# joiner class carries them in the scan copy, the format refusal
# and the code boundary. Noncharacters are U+FDD0 to U+FDEF and
# the last two codepoints of every plane.
_NONCHARACTER_CODES = frozenset(
    list(range(0xFDD0, 0xFDF0))
    + [plane + tail
       for plane in range(0, 0x110000, 0x10000)
       for tail in (0xFFFE, 0xFFFF)])
_BLANK_JOINER_CODES = frozenset(
    (0x2800, 0xFFFC, 0xFFFD)) | _NONCHARACTER_CODES
_IGNORABLE_DELETE.update({code: None for code in _BLANK_JOINER_CODES})
# Lane 5429, lane 5401 blocker 1: a combining acute on a claim
# letter passed while a reader still reads the claim. Combining
# marks fold out of the scan copy only, after decomposition, so
# an accented claim word reads as the claim it is and honest
# accented text stays clean. The original text is never edited
# and the format refusal does not name honest accents.
_COMBINING_MARK_DELETE = {
    code: None
    for code in range(0x110000)
    if unicodedata.category(chr(code)) in ("Mn", "Me")}


def _scan_copy(text):
    """Normalised copy for claim, shorthand, stage and dash judging.

    Lane 5364, root 6: NFKC folds fullwidth and compatibility
    shapes, the homoglyph map folds lookalike letters, dash
    lookalikes read as the banned dash they resemble, and default
    ignorable characters come out so a split claim word reads
    whole. Combining marks fold out of this copy only, so an
    accented claim word reads as the claim and honest accented
    text stays clean. Exact code matching never uses
    this copy; codes read the original text byte for byte.
    """
    mapped = text.translate(_SCAN_TRANSLATE)
    normalised = unicodedata.normalize("NFKC", mapped)
    decomposed = unicodedata.normalize("NFD", normalised)
    folded = decomposed.translate(_COMBINING_MARK_DELETE)
    return folded.translate(_IGNORABLE_DELETE)


# Hostile character classes, lane 5364 roots 7 and 9. Compiled
# once so counting a near 1 megabyte draft stays one C level pass
# per class. The zero width joiner and variation selectors stay
# lawful inside emoji and sit outside the format class.
# Lane 5429, lane 5401 blocker 2: the control class stopped at
# C0 and DEL, so C1 controls including the CSI escape introducer
# and NEL passed the pre-send gate whole. C1 refuses by class
# with counts only, beside C0 and DEL. Tab, newline and carriage
# return stay ordinary.
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
_BIDI_RE = re.compile(
    "[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]")
# Built from _IGNORABLE_RANGES so refusal and scan copy share
# one class. The zero width joiner and variation selectors stay
# lawful here because emoji needs them, and line and paragraph
# separators plus lone surrogates refuse beside the class.
# Bidi codes refuse under their own class above, not twice.
_BIDI_CODES = ({0x061C, 0x200E, 0x200F}
               | set(range(0x202A, 0x202F))
               | set(range(0x2066, 0x206A)))
_FORMAT_CODES = ((_IGNORABLE_CODES | _BLANK_JOINER_CODES)
                 - {0x200D} - _BIDI_CODES
                 - set(range(0xFE00, 0xFE10))
                 - set(range(0xE0100, 0xE01F0)))
_FORMAT_RE = re.compile(
    "[" + "".join(re.escape(chr(code)) for code in sorted(_FORMAT_CODES))
    + "\u2028\u2029\ud800-\udfff]")


def _hostile_character_findings(text):
    """Refuse control, format and bidi characters by class.

    Lane 5364, root 7: an ANSI escape or a bidi override rides
    through a pass and spoofs the rendered report after sending.
    Counts only in the detail, characters never echoed. Tab,
    newline and carriage return stay ordinary, and the zero width
    joiner plus variation selectors stay lawful inside emoji.
    """
    counts = {
        "control": len(_CONTROL_RE.findall(text)),
        "bidi": len(_BIDI_RE.findall(text)),
        "format": len(_FORMAT_RE.findall(text)),
    }
    findings = []
    for label in ("control", "bidi", "format"):
        if counts[label]:
            findings.append(_finding(
                "CONTROL_OR_FORMAT_CHARACTERS",
                "Draft carries " + str(counts[label]) + " " + label
                + " character(s) (count only, characters withheld). "
                "Remove them before sending; they spoof the rendered "
                "report."))
    return findings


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
    # Lane 5429, lane 5401 blocker 4: the path arm of the
    # evidence pattern backtracks over one long unbroken run, so
    # a 20000 character stage segment took seconds. An evidence
    # pointer is a short token, so overlong unbroken runs are
    # truncated in the judged copy only; trigger words and
    # ordinary pointers beside them still count.
    if len(segment) > 4096:
        segment = re.sub(
            r"\S{257,}", lambda match: match.group(0)[:256], segment)
    return bool(_EVIDENCE_RE.search(segment))


def _mask_quoted_compute(sentence):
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
    "delivered" is a claim word for the recipient receiving codes, both
    stay visible. Lane 390 judged the whole remainder after lane
    382 showed attached to the board, in today's board, on the
    recipient phone, board serves subscribers, beside codes in
    the recipient hand
    and governing today's board slipping through a verb list.
    Lane 405 added this product own places and audience after
    lane 399 showed the WhatsApp thread, visible in the app, on
    the website, true of the service, became true, for members,
    matches reality, in his inbox and after this morning send
    slipping through. A
    span is masked only where the text after the span is a talk
    predicate, needs evidence, is banned, is a claim word, must
    not appear and their kin, and the whole remainder after that
    predicate carries no applied board, codes, audience, recipient,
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
        r"recipient|owner|phone|hands?|public|everyone|everybody|anyone|"
        r"production|signup|sign-up|release|whatsapp|telegram|app|"
        r"website|service|inbox|thread|reality)\b",
        re.IGNORECASE,
    )

    # Lane 5429, lane 5401 blocker 4: judging the whole remainder
    # after every quoted span made masking quadratic in one
    # sentence, so a quote dense draft inside the byte cap ran
    # for hours. Judging is bounded per quoted span: only this
    # window after the span is read, and a remainder running past
    # the window is never masked, so an applied wording beyond
    # the window stays visible instead of being read whole.
    talk_window = 512

    def _talk_mention(after):
        truncated = len(after) > talk_window
        after = after[:talk_window]
        match = talk_predicate.match(after)
        if not match:
            return False
        remainder = re.split(r"[.!?\n]", after[match.end():], maxsplit=1)[0]
        if truncated and len(remainder) >= talk_window - match.end():
            return False
        # Channel reports names the discussion place, not the
        # board or the channel itself. Strip that phrase, then
        # judge what remains whole.
        remainder = re.sub(
            r"\b(?:board|whatsapp|telegram|channel|app|website|"
            r"service)\s+reports?\b|\breports?\b", " ", remainder,
            flags=re.IGNORECASE)
        return not applied_remainder.search(remainder)

    # Lane 5364, root 9: with no quote character and no the-word
    # mention in the sentence, masking cannot change a character,
    # so the sentence returns whole without the pattern scans.
    lowered = sentence.lower()
    if not any(quote in sentence for quote in "\"'`\u201c") \
            and not any(word in lowered for word in
                        ("word", "term", "label", "phrase", "claim")):
        return sentence
    chars = list(sentence)
    patterns = (
        r'"[^"]*"',
        "\u201c[^\u201d]*\u201d",
        r"`[^`]*`",
        r"(?<![\w])'[^']{1,60}'(?![\w])",
    )
    for pattern in patterns:
        for match in re.finditer(pattern, sentence):
            if not _talk_mention(
                    sentence[match.end():match.end() + talk_window + 1]):
                continue
            for index in range(match.start(), match.end()):
                chars[index] = " "
    masked = "".join(chars)

    def _mask_mention(match):
        if _talk_mention(masked[match.end():match.end() + talk_window + 1]):
            return match.group(1) + " " * len(match.group(2))
        return match.group(0)

    masked = re.sub(
        r"\b(the\s+(?:word|term|label|phrase|claim)\s+)(\w+)",
        _mask_mention,
        masked,
        flags=re.IGNORECASE,
    )
    return masked


# Lane 5415, blocker 6: caches were bounded by entry count, not
# bytes, so a long-lived direct caller retained hundreds of
# megabytes of long sentences. Only sentences under this named
# size bound are cached; longer sentences compute each time and
# are never retained.
MAX_CACHED_SENTENCE_CHARS = 4096


@functools.lru_cache(maxsize=128)
def _mask_quoted_cached(sentence):
    return _mask_quoted_compute(sentence)


def _mask_quoted(sentence):
    if len(sentence) > MAX_CACHED_SENTENCE_CHARS:
        return _mask_quoted_compute(sentence)
    return _mask_quoted_cached(sentence)


_mask_quoted.cache_info = _mask_quoted_cached.cache_info
_mask_quoted.cache_clear = _mask_quoted_cached.cache_clear


def _claim_is_negated(sentence, match_start):
    window = sentence[max(0, match_start - 48):match_start]
    return bool(_NEGATION_BEFORE_RE.search(window))


_PATTERN_CACHE = {}
_NEGATIVE_AFTER_RE = re.compile(
    r"\s*:\s*(no|not|never|nothing|none|zero|held|blocked|"
    r"pending|missing|absent|unknown|unproven|false)\b",
    re.IGNORECASE)


def _compiled(pattern):
    # Lane 5364, root 9: each pattern compiles once per process,
    # not once per sentence and label.
    compiled = _PATTERN_CACHE.get(pattern)
    if compiled is None:
        compiled = re.compile(pattern, re.IGNORECASE)
        _PATTERN_CACHE[pattern] = compiled
    return compiled


def _affirmative_matches(sentence, pattern):
    masked = _mask_quoted(sentence)
    for match in _compiled(pattern).finditer(masked):
        after = masked[match.end():match.end() + 16]
        if _NEGATIVE_AFTER_RE.match(after):
            continue
        if _claim_is_negated(masked, match.start()):
            continue
        yield match


def _affirmative_claim(sentence, word):
    for match in _affirmative_matches(sentence, r"\b" + re.escape(word) + r"\b"):
        return match
    return None


# Trigger substrings per phrase label, lane 5364 root 9. A phrase
# pattern cannot match where none of its trigger words appears, so
# the regex scan is skipped there. Triggers only ever skip work;
# they never decide a verdict.
_PHRASE_TRIGGERS = {
    "in production": ("production",),
    "ready": ("ready",),
    "working": ("working",),
    "green": ("green",),
    "rolled out": ("rolled",),
    "in effect": ("effect",),
    "all set": ("all",),
    "used": ("used", "fed", "drove"),
    "serving users": ("serving",),
    "switched on": ("switched", "turned"),
    "signup open": ("signup", "sign-up", "open"),
    "double negative outcome": ("un",),
    "board possession": ("board",),
    "code possession": ("code",),
    "using the board": ("using",),
    "checks passed": ("check", "test", "suite", "gate",
                      "everything", "ci"),
    "result stands": ("stands",),
    "in main": ("main",),
    "open to the public": ("open",),
    "board is up": ("board",),
    "in subscribers hands": ("hands",),
}


def _claimed_labels_compute(sentence):
    # Lane 5364, root 9: labels are computed once per distinct
    # sentence and cached, and a claim word absent from the lowered
    # sentence never reaches the regex scan. The verdicts are the
    # same list the uncached scan produced, in the same order.
    lowered = sentence.lower()
    labels = [word for word in CLAIM_WORDS
              if word in lowered and _affirmative_claim(sentence, word)]
    for label, pattern in CLAIM_PHRASES:
        triggers = _PHRASE_TRIGGERS.get(label, ())
        if triggers and not any(trigger in lowered
                                for trigger in triggers):
            continue
        if any(True for _ in _affirmative_matches(sentence, pattern)):
            labels.append(label)
    return tuple(labels)


@functools.lru_cache(maxsize=512)
def _claimed_labels_cached(sentence):
    return _claimed_labels_compute(sentence)


def _claimed_labels(sentence):
    # Same byte bound as _mask_quoted above, lane 5415 blocker 6.
    if len(sentence) > MAX_CACHED_SENTENCE_CHARS:
        return _claimed_labels_compute(sentence)
    return _claimed_labels_cached(sentence)


_claimed_labels.cache_info = _claimed_labels_cached.cache_info
_claimed_labels.cache_clear = _claimed_labels_cached.cache_clear


def _finding(code, detail, sentence=""):
    # Lane 5429, lane 5401 blocker 4: finding detail is bounded
    # in the checker itself, not only at the gate after the
    # work, so no caller prints a whole segment back. A detail
    # past the bound is withheld by length only.
    if len(detail) > 300:
        detail = ("Finding detail withheld at length "
                  + str(len(detail))
                  + " (length only, value withheld).")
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
# widened the class: subscribers using it, the recipient has
# the codes,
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
    """Bounded repr for refusal messages, bounded before repr.

    Lane 2641: printing a huge integer in full breaks on the
    integer digit limit, so the refusal itself crashed unnamed.
    Lane 5415, blocker 3: repr of a huge container built the
    whole text before truncating, so refusal cost was unbounded.
    Containers, long text and huge numbers are named by type and
    length; only short plain scalars are ever repr-ed.
    """
    # Lane 5429, lane 5401 blocker 5: a subclass whose repr
    # raises crashed the refusal itself. Only exact plain types
    # are ever repr-ed or measured; every other shape, subclass
    # included, is named by type only and never repr-ed.
    if type(value) in (list, tuple, dict, set, frozenset):
        return ("<" + type(value).__name__ + " of "
                + str(len(value)) + " item(s)>")
    if type(value) is str:
        if len(value) > 60:
            return repr(value[:57]) + "..."
        return repr(value)
    if type(value) is bool or value is None \
            or type(value) is float:
        return repr(value)
    if type(value) is int:
        if value.bit_length() > 200:
            return "<int too large to print>"
        return repr(value)
    return "<" + type(value).__name__ + ">"


# Enumerated state facts, lane 5364 root 1. These are the only
# states the contradiction checks understand, so they are the only
# states a caller may record. The empty string stays a recorded
# three odds manifest state because the check already reads it as
# empty beside null.
_STATE_FACTS = {
    "merged_scope": frozenset(("local", "main")),
    "oracle_views": frozenset(
        ("present_not_consumed", "present_consumed", "absent")),
    "three_odds_manifest": frozenset(("present", "empty", "null", "")),
}
_KNOWN_FACT_KEYS = frozenset((
    "three_odds_manifest", "merged_scope", "oracle_views",
    "expected_goals_consumed", "merged", "live", "delivered",
    "proven", "audience_names",
))
# Configured audience names, lane 5429 rename decision: the
# recipient name lives in the coordinator facts file, never in
# this code. Generic roles are the built in default in the
# patterns below. A supplied name folds to the generic recipient
# token in the scan copy, so named recipient sentences flag
# exactly as the generic shapes do. With no name supplied, a
# named recipient sentence reads as generic text: that limit is
# named here and in the packet, never silent.
MAX_AUDIENCE_NAMES = 20
MAX_AUDIENCE_NAME_CHARS = 64

# Inline judged vocabulary, lane 5538 lane 5519 blocker 1: the
# three odds shapes, the lane claim shape, the verification
# phrase and the contradiction synonym shapes were judged from
# pattern literals inside lint_report, outside every list the
# reserved audience derivation read, so a supplied name that
# was an inline word, filled, rebuilt, populated, legs,
# combined, slip, trial or manifest, folded that word to the
# recipient token and erased the claim, and a shorthand token
# supplied as a name erased its own finding the same way.
# Every inline pattern now lives in a named constant here and
# lint_report judges through the constants, so the derivation
# below reads the same lists the checker judges and a new
# inline word is reserved by construction. The guard test
# derives from _INLINE_JUDGED_PATTERNS beside the claim lists,
# so list drift fails loud. Words whose folding can only add
# a finding, negation, evidence and talk mention vocabulary,
# stay outside this set by design: folding them unmasks or
# unnegates a claim, it never erases one.
_VERIFICATION_PATTERN = (
    r"\b(coordinator\s+verified|verified\s+the\s+artefact|"
    r"recounted|reproduced|read\s+the\s+artefact|"
    r"checked\s+the\s+artefact)\b")
_LANE_CLAIM_PATTERN = (
    r"(?:\blane\s+\d+\b[^.;]{0,60}?\b(?:reports?|says?|claims?|"
    r"states?|found|confirms?|verified|completed|finished|"
    r"delivered|built|fixed|resolved|closed)\b"
    r"|\baccording\s+to\s+lane\s+\d+\b"
    r"|\blane\s+\d+\s+(?:record|report)\s+(?:says|shows|states)\b)")
_THREE_ODDS_PATTERN = r"\b3\s+odds\b"
_THREE_ODDS_DISCREPANCY_PATTERN = r"\b(discrepancy|stale|mismatch)\b"
_THREE_ODDS_CONTEXT_PATTERN = (
    r"\b(rebuilt|filled|fixed|available|ready|populated)\b"
    r"[^.]{0,40}?\bslip\b"
    r"|\bslip\b[^.]{0,40}?\b(rebuilt|filled|fixed|available|"
    r"ready|populated)\b"
    r"|\bcarries\b[^.]{0,40}?\b(?:legs?|selections?)\b"
    r"|\b(?:holds|contains|has)(?!\s+(?:no|not|never|zero|"
    r"none)\b)[^.]{0,40}?\b(?:legs?|selections?|code)\b"
    r"|\btotalling\s+\d|\btotaling\s+\d")
_THREE_ODDS_PROGRESS_PATTERN = (
    r"\b(rebuilt|filled|fixed|ready|complete|done|resolved|"
    r"closed|working|available|launched|operational|live|"
    r"delivered|present|populated)\b")
_THREE_ODDS_COMBINED_PATTERN = (
    r"\blegs?\s+combined\b|\bcombined\s+(?:to\s+)?\d")
_THREE_ODDS_CARRIES_PATTERN = (
    r"\bcarries\b[^.]{0,40}?\b(?:legs?|selections?)\b"
    r"|\b(?:holds|contains|has)(?!\s+(?:no|not|"
    r"never|zero|none)\b)[^.]{0,40}?"
    r"\b(?:legs?|selections?|code)\b"
    r"|\btotalling\s+\d|\btotaling\s+\d"
    r"|\bis\s+back\b")
_THREE_ODDS_CODE_PATTERN = (
    r"\bslip\s+code\b|\bcode\s+is\s+present\b")
_THREE_ODDS_SIGNUP_PATTERN = (
    r"\b(signup|sign-up|free\s+trial|new\s+users?)\b")
_THREE_ODDS_SIGNUP_PROGRESS_PATTERN = (
    r"\b(available|present|ready|code|legs?|combined|"
    r"filled|back)\b")
_THREE_ODDS_ACTION_PATTERN = (
    r"\b(rebuilt|fixed|populated|ready|available|launched|"
    r"operational|delivered)\b|\bis\s+back\b")
_THREE_ODDS_MANIFEST_PATTERN = r"\bmanifest\b"
_THREE_ODDS_STATE_PATTERN = r"\b(null|empty)\b"
_LIVE_INLINE_PATTERN = (
    r"\bin production\b|\brolled[-\s]out\b"
    r"|\bserving\s+(?:users|customers|subscribers)\b"
    r"|\b(?:switched|turned)\s+on\b"
    r"|\b(?:signup|sign-up)\s+(?:is\s+)?open\b"
    r"|\bopen\s+for\s+(?:signup|sign-up|new\s+users)\b"
    r"|\b(?:not|never)\s+un(?:live|deployed|"
    r"launched|released|operational)\b")
_USED_INLINE_PATTERN = (
    r"\bused\s+(?:in|by|for)\s+(?:the\s+)?"
    r"(?:analysis|picks|selections|board)\b"
    r"|\b(?:fed|drove)\s+(?:the\s+)?"
    r"(?:analysis|picks|selections|board)\b")
_PROVEN_SYNONYM_PATTERN = (
    r"\b(?:result|board|issue|work|fix|it|this)\b[^.;]{0,24}?"
    r"\b(?:verified|confirmed)\b"
    r"|\b(?:is|are|was|were)\s+(?:verified|confirmed)\b")
_DELIVERED_INLINE_PATTERN = (
    r"\b(?:not|never)\s+un(?:delivered|"
    r"shipped|sent|published)\b")
_PROVEN_INLINE_PATTERN = (
    r"\b(?:not|never)\s+un(?:proven|validated|"
    r"verified|confirmed)\b")
# Smoothing connectors judged between a smoothing pair: a
# supplied name that was the connector word folded it to the
# recipient token and the pair no longer joined.
_SMOOTHING_CONNECTORS = ("and", "so", "therefore", "thus")
# Contradiction claim words judged through _any_claim inside
# lint_report, named here so the derivation reads them too.
_CONTRADICTION_CLAIM_WORDS = (
    "live", "deployed", "launched", "operational", "released",
    "adopted", "integrated", "wired", "consumed", "delivered",
    "shipped", "sent", "published", "proven", "validated",
)
_INLINE_JUDGED_PATTERNS = (
    _VERIFICATION_PATTERN,
    _LANE_CLAIM_PATTERN,
    _THREE_ODDS_PATTERN,
    _THREE_ODDS_DISCREPANCY_PATTERN,
    _THREE_ODDS_CONTEXT_PATTERN,
    _THREE_ODDS_PROGRESS_PATTERN,
    _THREE_ODDS_COMBINED_PATTERN,
    _THREE_ODDS_CARRIES_PATTERN,
    _THREE_ODDS_CODE_PATTERN,
    _THREE_ODDS_SIGNUP_PATTERN,
    _THREE_ODDS_SIGNUP_PROGRESS_PATTERN,
    _THREE_ODDS_ACTION_PATTERN,
    _THREE_ODDS_MANIFEST_PATTERN,
    _THREE_ODDS_STATE_PATTERN,
    _LIVE_INLINE_PATTERN,
    _USED_INLINE_PATTERN,
    _PROVEN_SYNONYM_PATTERN,
    _DELIVERED_INLINE_PATTERN,
    _PROVEN_INLINE_PATTERN,
)

# Lane 5482, lane 5477 blocker and lane 5478 blocker 1: a
# configured name that is itself claim, stage, generic audience
# or board vocabulary folds that word to the recipient token
# everywhere and erases the very claim it should judge, so any
# reserved token inside a supplied name refuses by name, judged
# on the folded name so an accented or dotted spelling of a
# reserved word refuses the same way. Lane 5495, lane 5491
# blocker 1 and lane 5490 fresh blocker: the hand list covered
# the board and code nouns but missed the verbs, auxiliaries
# and shape words the same shapes bind to, access, holds,
# contains, everything, passed, build, signup, serving and
# their kin, so a state shape word supplied as a name still
# erased the claim one word over. The reserved set now derives
# from the claim words, stage fields, claim phrase labels and
# patterns, phrase triggers, smoothing pairs and negative stage
# starts where those lists already live, so a new claim phrase
# word is reserved by construction and the lists cannot drift.
# Lane 5538, lane 5519 blocker 1: the derivation still stopped
# short of the vocabulary judged inline, the three odds shapes
# and the shorthand tokens, so filled, rebuilt, populated,
# legs, combined and EV supplied as names erased their claims.
# The inline patterns live in named constants above and the
# derivation reads them, the shorthand tokens, the smoothing
# connectors, the contradiction claim words and the fact keys
# and state values beside the claim lists, so every list the
# checker judges is reserved by construction. A guard test
# derives from the same lists and fails loud if a derived
# token ever stops being reserved. Singular forms ride beside
# plural pattern tokens,
# checks beside check, because the pattern quantifier makes
# both spellings judge. A one letter token followed by a dot
# in the supplied name is an initial, not vocabulary, so
# A. Bello stays lawful beside the reserved word a.
# Lane 5630, lane 5589 blocker: the double negative shapes
# judge un plus a claim word as one compound token, unlive,
# undelivered, unmerged and their kin, but the token scan
# split the compound into un beside the claim word, so the
# compound spelling itself was not reserved and a supplied
# name that was the compound folded it to the recipient token
# and erased the claim, probed in 28 shapes. The scan now
# reads each un compound group in the same pattern lists and
# reserves the compound beside the split tokens, so a new
# compound word in a double negative shape is reserved by
# construction and the guard test deriving the compounds
# beside the tokens fails loud on drift. A name that is only
# a substring of a compound stays lawful.
def _pattern_tokens(pattern):
    """Literal words a claim label or pattern judges.

    Escapes and character classes carry no vocabulary, so they
    come out before the word scan. The double negative shape
    un plus a claim word judges the compound as one token, so
    each compound in an un group reserves beside un and the
    claim word, both spellings where a quantifier makes both
    judge, uncomplete beside uncompleted.
    """
    tokens = set()
    for group in re.findall(r"un\(\?:([^)]*)\)", pattern):
        for word in group.split("|"):
            word = word.strip().lower()
            if word.endswith("?") and word[:-1].isalpha():
                tokens.add("un" + word[:-1])
                tokens.add("un" + word[:-2])
            elif word.isalpha():
                tokens.add("un" + word)
    plain = re.sub(r"\\.", " ", pattern)
    plain = re.sub(r"\[[^\]]*\]", " ", plain)
    tokens.update(re.findall(r"[a-z]+", plain.lower()))
    return frozenset(tokens)


def _reserved_audience_tokens():
    tokens = set(CLAIM_WORDS) | set(STAGE_FIELDS)
    for label, pattern in CLAIM_PHRASES:
        tokens |= _pattern_tokens(label)
        tokens |= _pattern_tokens(pattern)
    for triggers in _PHRASE_TRIGGERS.values():
        for trigger in triggers:
            tokens |= _pattern_tokens(trigger)
    for pair in _SMOOTHING_PAIRS:
        for phrase in pair:
            tokens |= _pattern_tokens(phrase)
    for start in _NEGATIVE_STAGE_STARTS:
        tokens |= _pattern_tokens(start)
    # Lane 5538: inline judged patterns, shorthand tokens,
    # smoothing connectors, contradiction claim words and the
    # fact keys and state values, read from the named lists
    # above so the derivation cannot drift from the checker.
    for pattern in _INLINE_JUDGED_PATTERNS:
        tokens |= _pattern_tokens(pattern)
    tokens |= {token.lower() for token in _SHORTHAND}
    tokens |= set(_SMOOTHING_CONNECTORS)
    tokens |= set(_CONTRADICTION_CLAIM_WORDS)
    for key in _KNOWN_FACT_KEYS:
        tokens |= _pattern_tokens(key.replace("_", " "))
    for key, states in _STATE_FACTS.items():
        tokens |= _pattern_tokens(key.replace("_", " "))
        for state in states:
            tokens |= _pattern_tokens(state.replace("_", " "))
    # Generic audience and board nouns the shapes bind to.
    tokens |= {
        "board", "code", "codes", "main", "recipient",
        "owner", "possession", "hands", "hand",
    }
    tokens |= {token[:-1] for token in list(tokens)
               if len(token) > 2 and token.endswith("s")}
    return frozenset(tokens)


_RESERVED_AUDIENCE_TOKENS = _reserved_audience_tokens()


def _folded_audience_name(name):
    """Configured name folded through the draft scan copy.

    Lane 5482: the pattern was built from the raw supplied name
    and applied to the normalised scan copy, so an accented
    name never matched its own accented sentence. Folding the
    name through the same scan copy, apostrophe shapes read as
    the straight apostrophe, makes plain, accented and
    apostrophe spellings judge the same sentence. Exact codes
    still read the original text, never this copy.
    """
    return _scan_copy(str.strip(name)).replace("\u2019", "'")


def _audience_name_pattern(name):
    """Pattern for one folded configured name in the scan copy.

    Lane 5482: the blanket word boundary after a dotted
    initial could never hold before a space, so that honest
    name never matched. The pattern is bound by the name own
    edge characters instead. Lane 5495, lane 5490 fresh
    blocker: a dot neighbour on either side blocked a name at
    sentence end, codes with Adaeze full stop, because the
    sentence-final dot read as a joining neighbour. A dot
    joins only where it joins word characters, a domain or
    file shape carrying the name, while a sentence-final dot,
    spaces, brackets, commas and line ends stay honest
    boundaries and dotted initials inside the name match as
    written. Lane 5538, lane 5519 blocker 2: the dot bound
    still read every dot between word characters as joining,
    so a name beside a sentence dot with no following space,
    codes with Adaeze full stop Next sentence, never matched.
    The dot neighbour now judges in _fold_audience_name,
    where the neighbour characters are visible: a dot joins
    only a domain or file token, a lowercase, digit or
    underscore label after the dot or a lowercase name start
    after a joining dot, while a sentence dot before a
    capital sentence start stays an honest boundary on
    either side. A capital label after the dot reads as a
    sentence start by design, and a lowercase sentence start
    after a dot reads as a domain label: both readings are
    named here, never silent. Internal spaces match any
    whitespace run and either apostrophe shape matches the
    folded straight apostrophe. Lane 5538, lane 5520 security
    blocker 3: every space in a many space name became its
    own whitespace run in the pattern, so the runs backtracked
    against a long space run in the text without bound, a
    20 space name against 60 spaces timed out. Each run of
    spaces in the folded name collapses to one whitespace
    run here, so honest one space, double space and two word
    names match the same sentences inside the bound.
    """
    folded = _folded_audience_name(name)
    parts = []
    previous_space = False
    for char in folded:
        if char == " ":
            if not previous_space:
                parts.append(r"\s+")
            previous_space = True
            continue
        previous_space = False
        if char == "'":
            parts.append(r"['\u2019]")
        else:
            parts.append(re.escape(char))
    return r"(?<!\w)" + "".join(parts) + r"(?!\w)"


def _fold_audience_name(text, name):
    """Fold one configured name to the recipient token.

    Lane 5538, lane 5519 blocker 2: the dot neighbour bound
    lives here, where the characters beside the match are
    visible, instead of in lookarounds that cannot tell a
    sentence dot from a domain dot. A dot after the name
    joins only where a lowercase, digit or underscore label
    follows it, adaeze.example and adaeze.5 stay blocked,
    while a capital sentence start after the dot folds,
    Adaeze.Next sentence. A dot before the name joins only
    where a word character stands before the dot and the
    name starts lowercase in the text, www.adaeze stays
    blocked, while a capital name after a sentence dot
    folds, ready.Adaeze has the codes.
    """
    def replace(match):
        whole = match.string
        after = whole[match.end():match.end() + 2]
        if len(after) == 2 and after[0] == "." and (
                after[1].islower() or after[1].isdigit()
                or after[1] == "_"):
            return match.group(0)
        before = whole[max(0, match.start() - 2):match.start()]
        if len(before) == 2 and before[1] == "." and (
                before[0].isalnum() or before[0] == "_") \
                and not match.group(0)[:1].isupper():
            return match.group(0)
        return "recipient"

    return re.sub(_audience_name_pattern(name), replace,
                  text, flags=re.IGNORECASE)


def _name_has_reserved_token(name):
    """True where a folded name carries reserved vocabulary.

    Lane 5495: tokens judge on the folded name, so an accented
    spelling of a reserved word refuses the same way. A one
    letter token followed by a dot is an initial, A. Bello,
    not the reserved word a, so it stays lawful; the same
    letter standing alone as a name refuses.
    """
    folded = _folded_audience_name(name).lower()
    for match in re.finditer(r"[0-9a-z]+", folded):
        token = match.group(0)
        if len(token) == 1 and folded[match.end():match.end() + 1] == ".":
            continue
        if token in _RESERVED_AUDIENCE_TOKENS:
            return True
    return False


def _validate_facts(facts):
    """Refuse mistyped facts by name instead of reading them as no truth.

    Lane 299: facts live as the string "false" or as zero passed a
    live claim with no contradiction, because the check is identity
    with False and a JSON facts file can carry either shape by
    mistake. Booleans for merged, live, delivered and proven, a
    number for expected goals consumed, enumerated states exactly
    or null for the named states, and no unknown keys.
    """
    # Lane 5495, lane 5491 blocker 2: a facts mapping subclass
    # whose contains or get raises crashed unnamed, the same
    # hostile direct shape class the audience surface closed
    # one surface over. Facts and every value below read
    # through exact plain types only, so a subclass shape
    # refuses by name instead of running caller code.
    # Lane 5538, lane 5519 blocker 3: the facts keys sat one
    # surface over from the values, so a key string subclass
    # whose equality or hash raises crashed unnamed in the
    # contains and unknown key checks below. Every key reads
    # through the exact plain type only, before any equality
    # or hash use, and a non-string key refuses by type name.
    if type(facts) is not dict:
        raise ValueError("facts must be a mapping of verified artefact "
                         "truth, got " + type(facts).__name__)
    for key in facts:
        if type(key) is not str:
            raise ValueError(
                "facts carries an unknown key shape: keys must "
                "be plain strings, got "
                + type(key).__name__
                + "; a hostile key shape is refused by name")
    for key in ("merged", "live", "delivered", "proven"):
        if key in facts and type(facts[key]) is not bool:
            raise ValueError(
                "facts['" + key + "'] must be a boolean true or false, "
                "got " + _short_repr(facts[key]) + "; a mistyped fact is refused "
                "by name, never read as no truth")
    if "expected_goals_consumed" in facts:
        value = facts["expected_goals_consumed"]
        if type(value) not in (int, float) \
                or (type(value) is float
                    and not math.isfinite(value)) or value < 0:
            raise ValueError(
                "facts['expected_goals_consumed'] must be a finite number "
                "at or above zero, got "
                + _short_repr(value) + "; a mistyped fact is refused by name")
    # Lane 5364, root 1: state facts are enumerated exactly. A
    # case or whitespace variant used to read as no truth and
    # switch its contradiction check off, the same class lane 299
    # fixed for boolean facts. Unknown states refuse by name;
    # null stays lawful as no recorded state.
    for key, states in _STATE_FACTS.items():
        if key in facts and facts[key] is not None \
                and not (type(facts[key]) is str
                         and facts[key] in states):
            raise ValueError(
                "facts['" + key + "'] must be one of "
                + ", ".join(sorted(repr(state) for state in states))
                + " or null, got " + _short_repr(facts[key])
                + "; a mistyped state is refused by name, never read "
                "as no truth")
    if "audience_names" in facts:
        names = facts["audience_names"]
        # Lane 5482, lane 5478 blocker 1: a name string subclass
        # whose strip raises and a names list subclass whose
        # length raises crashed unnamed on this surface. The
        # list and each name are read through exact plain types
        # only, strip and length included, so a subclass shape
        # refuses by name instead of running caller code. The
        # space between name words stays lawful here even
        # though the hostile code root refuses whitespace
        # inside an exact code.
        if type(names) not in (list, tuple) \
                or len(names) > MAX_AUDIENCE_NAMES or any(
                    type(name) is not str or not str.strip(name)
                    or len(name) > MAX_AUDIENCE_NAME_CHARS
                    or not str.strip(name)[0].isalnum()
                    or any(not (char.isalnum()
                                or char in " -'.\u2019")
                           or (char != " "
                               and _hostile_code_char(char))
                           for char in name)
                    or _name_has_reserved_token(name)
                    for name in names):
            raise ValueError(
                "facts['audience_names'] must be a list of at most "
                + str(MAX_AUDIENCE_NAMES) + " plain audience names "
                "of at most " + str(MAX_AUDIENCE_NAME_CHARS)
                + " characters, none of them claim, stage, "
                "generic audience or board vocabulary "
                "(value withheld, lengths only)")
    unknown = [key for key in facts if key not in _KNOWN_FACT_KEYS]
    if unknown:
        # Lane 5415, blocker 3: a huge integer key crashed this
        # detail through str(key). Keys are named by shape only,
        # a string by its length and any other key by its type,
        # never converted to text.
        shapes = [
            "str length " + str(len(key)) if type(key) is str
            else type(key).__name__
            for key in unknown[:10]]
        raise ValueError(
            "facts carries " + str(len(unknown)) + " unknown key(s) "
            "(key shapes only: " + ", ".join(shapes)
            + "); known keys are "
            + ", ".join(sorted(_KNOWN_FACT_KEYS)))


# Separator neighbours that join a code token, lane 5429 lane
# 5401 blocker 3: a middle dot joined code counted as a whole
# token. The named middle dot shapes join, beside the blank
# joiner class above. Lane 5482, lane 5478 blocker 2: bullet,
# dot operator, one dot leader, word separator middle dot,
# raised dot and runic single punctuation joined a code the
# same way and counted as preserved. This is a named list of
# joining punctuation a reader reads as one token separator,
# never every punctuation shape in unicode; a shape outside
# the list is a named limit, and honest punctuation, brackets,
# commas and line ends stay boundaries.
_SEPARATOR_JOINER_CODES = frozenset(
    (0x00B7, 0x0387, 0x2027, 0x30FB, 0xFF65,
     0x2022, 0x22C5, 0x2219, 0x2024, 0x2E31, 0x2E33, 0x16EB))


def _hostile_code_char(char):
    """True where a character can never ride inside an exact code.

    Lane 5429, lane 5401 blocker 3: only characters below 32
    refused, so a code carrying a bidi override or a C1 control
    read as a lawful code shape. Control, format, bidi, blank
    joiner, separator and surrogate shapes refuse by length
    only at the caller. Lane 5482, lane 5478 blocker 2: a
    space, a non-breaking space, a combining mark, a banned
    dash or a bullet inside the expected code itself read as a
    lawful code shape, so a token no reader copies as one code
    could read as preserved. Whitespace, combining mark and
    banned dash shapes refuse through this same root at the
    checker and the gate. Honest code letters, digits, hyphen
    and underscore stay lawful.
    """
    code = ord(char)
    if code < 32 or 0x7F <= code <= 0x9F or 0xD800 <= code <= 0xDFFF:
        return True
    if code in _IGNORABLE_CODES or code in _BLANK_JOINER_CODES \
            or code in _SEPARATOR_JOINER_CODES:
        return True
    if char in _BANNED_DASHES or char.isspace():
        return True
    category = unicodedata.category(char)
    return category.startswith("M") or category in (
        "Cc", "Cf", "Zl", "Zp", "Zs")


def _validate_expected_codes(expected_codes):
    """Refuse hostile exact-code shapes by name, length only.

    Lane 5364, root 4: a string expected_codes used to iterate
    character by character and an empty code passed as preserved.
    The caps mirror the gate: at most 50 codes of 128 characters.
    Lane 5495, lane 5491 blocker 2: an expected codes list
    subclass whose length raises and an exact code string
    subclass whose length raises crashed unnamed. The list and
    each code read through exact plain types only, length
    included, so a subclass shape refuses by name instead of
    running caller code. Honest plain list, tuple and code
    shapes stay unchanged.
    """
    if expected_codes is None:
        return []
    if type(expected_codes) not in (list, tuple):
        raise ValueError(
            "expected_codes must be a list of exact code strings, got "
            + type(expected_codes).__name__)
    if len(expected_codes) > MAX_CODES:
        raise ValueError(
            "expected_codes carries " + str(len(expected_codes))
            + " codes; at most " + str(MAX_CODES) + " exact codes")
    for code in expected_codes:
        if type(code) is not str or not code \
                or len(code) > MAX_CODE_CHARS or any(
                    _hostile_code_char(char) for char in code):
            length = len(code) if type(code) is str else -1
            raise ValueError(
                "exact code shape is invalid (code length "
                + str(length) + ", value withheld)")
    return list(expected_codes)


def _code_preserved(text, code):
    """True where the code stands as a whole token in the original.

    Lane 5364, root 8: the boundary is unicode aware. A letter,
    digit, underscore, hyphen, combining mark, format character,
    variation selector, blank, filler or object replacement joined
    to either side makes the token a
    different token from the code a reader copies. Punctuation,
    brackets, quotes and line ends stay honest boundaries.
    """
    start = 0
    while True:
        index = text.find(code, start)
        if index < 0:
            return False
        before = text[index - 1] if index > 0 else ""
        after_at = index + len(code)
        after = text[after_at] if after_at < len(text) else ""
        if not _joined_to_code(before) and not _joined_to_code(after):
            return True
        start = index + 1


def _joined_to_code(char):
    if not char:
        return False
    if char in "_-" or char.isalnum():
        return True
    # Lane 5415, blocker 4: braille blank and object replacement
    # neighbours counted as honest boundaries, and filler shapes
    # join through the default ignorable class. Lane 5429 adds
    # the replacement and noncharacter blank joiners and the
    # middle dot separator shapes to the same boundary. Lane
    # 5482 adds the bullet, dot operator, dot leader, word
    # separator, raised dot and runic separator shapes through
    # the same named class above.
    if ord(char) in _BLANK_JOINER_CODES \
            or ord(char) in _SEPARATOR_JOINER_CODES \
            or ord(char) in _IGNORABLE_CODES:
        return True
    category = unicodedata.category(char)
    return category.startswith("M") or category in ("Cf", "Zl", "Zp")


def lint_report(text, facts=None, expected_codes=None, profile="coordinator"):
    """Return {"ok": bool, "findings": [...]} for one report text.

    facts carries artefact truth the coordinator already verified, for
    contradiction checks. Known keys: three_odds_manifest, merged_scope,
    oracle_views, expected_goals_consumed, merged, live, delivered, proven,
    audience_names. Audience names are configured recipient names
    supplied through facts; generic roles are the built in default,
    and with no name supplied a named recipient sentence reads as
    generic text, a named limit.
    expected_codes lists exact booking codes that must appear byte for
    byte as whole tokens. Profile coordinator requires the six stage
    fields. Profile channel is for delivery messages, which carry no
    stage fields: claim, shorthand, dash, exact code, lane claim and
    contradiction checks stay on, stage checks stay off.
    """
    # Lane 5538, lane 5519 blocker 3: a profile string
    # subclass whose equality raises crashed unnamed at this
    # check, the same hostile direct shape class the facts
    # and code surfaces closed. The profile reads through
    # the exact plain type only, before any equality use.
    if type(profile) is not str \
            or profile not in ("coordinator", "channel"):
        raise ValueError("profile must be coordinator or channel")
    # Lane 5364, root 4: falsy non-mapping facts used to coerce to
    # an empty mapping before validation, and non-text input
    # crashed unnamed. Both refuse by name at the boundary. A
    # facts value of None stays the documented no-facts default
    # for the direct checker; the coordinator boundary above
    # still requires an explicit mapping.
    # Lane 5495, lane 5491 blocker 2: a report text string
    # subclass is the same hostile direct shape, so the text
    # reads through the exact plain type only beside facts and
    # codes, and a subclass shape refuses by name.
    if type(text) is not str:
        raise ValueError(
            "report text must be a string, got "
            + type(text).__name__)
    # Lane 5429, lane 5401 blocker 4: the direct checker
    # accepted text past the 1 megabyte draft cap, so the
    # mirrored caps stopped at codes. The direct text bound
    # mirrors the gate, counted in UTF-8 bytes, refused by
    # length only before any scan work runs.
    if len(text) > MAX_DRAFT_BYTES or len(
            text.encode("utf-8", "surrogatepass")) > MAX_DRAFT_BYTES:
        raise ValueError(
            "report text is larger than " + str(MAX_DRAFT_BYTES)
            + " bytes (length only, value withheld)")
    if facts is None:
        facts = {}
    _validate_facts(facts)
    expected_codes = _validate_expected_codes(expected_codes)
    # Roots 6 and 7: hostile characters refuse on the original
    # text, every listed scan judges the normalised scan copy,
    # and exact codes below still read the original byte for byte.
    findings = _hostile_character_findings(text)
    original_text = text
    text = _scan_copy(text)
    # Configured audience names fold to the generic recipient
    # token in the scan copy only, lane 5429 rename decision, so
    # every generic recipient shape below judges a named
    # recipient sentence exactly as it judges the generic one.
    # Exact codes still read the original text byte for byte.
    for name in facts.get("audience_names") or ():
        # Lane 5482: fold the name through the same scan copy
        # and bound it by its own edge characters, so accented,
        # apostrophe and dotted honest names flag exactly as
        # the generic shape does. Lane 5538: the dot neighbour
        # judges in the fold, so a sentence dot with no
        # following space stays an honest boundary.
        text = _fold_audience_name(text, name)
    sentences = _sentences(text)

    for char, name in _BANNED_DASHES.items():
        if char in original_text:
            findings.append(_finding("BANNED_DASH", "Report contains a banned " + name + "."))

    # Root 9: stage entries are read once and reused by the stage,
    # disguised claim and negative merged checks below.
    entries = _stage_entries(text)
    if profile == "coordinator":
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
                # Lane 5429, lane 5401 blocker 4: the detail
                # joined the whole segment text with no bound.
                # Entry previews are bounded per entry and in
                # count, with the entry total named, so detail
                # work and output stay inside the bound above.
                previews = " | ".join(
                    segment.strip()[:60] for segment in segments[:3])
                findings.append(_finding(
                    "DUPLICATE_STAGE_CONTRADICTION",
                    "Stage '" + field + "' carries contradictory entries ("
                    + str(len(segments)) + " entries, previews only): "
                    + previews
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
            re.search(_VERIFICATION_PATTERN,
                      candidate.lower()) and _has_evidence(candidate))

    verification_sentences = [candidate for candidate in sentences
                              if _is_verification(candidate)]
    # Lane 5364, root 9: verification labels are computed once,
    # not once per lane sentence. Each verification sentence
    # contributes its whole-sentence labels to other sentences and
    # its clause labels, from the verification phrase onward, to
    # itself, exactly as the per-sentence scan judged before.
    _verification_phrase = re.compile(
        _VERIFICATION_PATTERN, re.IGNORECASE)
    verification_full = {}
    verification_clause = {}
    verification_label_counts = {}

    def _normalised_sentence(candidate):
        # Lane 5429, lane 5426 blocker 2: deduplication by exact
        # string left a respelled duplicate, one extra space or
        # a lowercased first word, naming its own lane claim.
        # Verification sentences count once by normalised form,
        # case and whitespace folded.
        return " ".join(candidate.casefold().split())

    # Lane 5415, blocker 2: identical verification sentences
    # count once. Counting every occurrence let a duplicated
    # sentence name its own lane claim through the whole labels.
    seen_verification = {}
    for candidate in verification_sentences:
        seen_verification.setdefault(
            _normalised_sentence(candidate), candidate)
    for normalised, candidate in seen_verification.items():
        full = set(_claimed_labels(candidate)) - {"verified", "confirmed"}
        match = _verification_phrase.search(candidate)
        clause_text = candidate[match.start():] if match else candidate
        clause = set(_claimed_labels(clause_text)) \
            - {"verified", "confirmed"}
        verification_full[normalised] = full
        verification_clause[normalised] = clause
        for label in full:
            verification_label_counts[label] = \
                verification_label_counts.get(label, 0) + 1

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
        lowered_segment = masked_segment.lower()
        for first, second in _SMOOTHING_PAIRS:
            # Root 9: a smoothing pair cannot match where either
            # word is absent, so the regex scan is skipped there.
            if first not in lowered_segment \
                    or second not in lowered_segment:
                continue
            pattern = (
                r"\b" + first + r"\b(?!\s*:)[^.;]{0,40}?"
                r"(?:,|;|-|\b(?:" + "|".join(_SMOOTHING_CONNECTORS)
                + r")\b|/)"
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

        lane_match = re.search(_LANE_CLAIM_PATTERN, lower)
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

            # Labels named by other verification sentences count
            # whole. The lane sentence itself, where it is also a
            # verification sentence, counts only its clause labels,
            # so the lane claim cannot name itself. A label named
            # just before the verification phrase in another
            # sentence still counts through that sentence whole.
            normalised_sentence = _normalised_sentence(sentence)
            named = {
                label for label, count
                in verification_label_counts.items()
                if count - (1 if label in verification_full.get(
                    normalised_sentence, ()) else 0) > 0}
            named |= verification_clause.get(normalised_sentence, set())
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
            # Root 9: an absent token never reaches the regex scan.
            if token not in sentence and token.lower() not in lower:
                continue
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
            if not re.search(_THREE_ODDS_PATTERN, lowered):
                # A slip progress sentence anywhere after a 3 odds
                # sentence in the same report carries the claim by
                # context, pronoun continuation included, unless it
                # names the discrepancy itself.
                if re.search(_THREE_ODDS_DISCREPANCY_PATTERN, lowered):
                    return False
                return bool(context and re.search(
                    _THREE_ODDS_CONTEXT_PATTERN, lowered))
            return bool(
                re.search(_THREE_ODDS_PROGRESS_PATTERN, lowered)
                or re.search(_THREE_ODDS_COMBINED_PATTERN, lowered)
                or re.search(_THREE_ODDS_CARRIES_PATTERN, lowered)
                or re.search(_THREE_ODDS_CODE_PATTERN, lowered)
                or (re.search(_THREE_ODDS_SIGNUP_PATTERN, lowered)
                    and re.search(
                        _THREE_ODDS_SIGNUP_PROGRESS_PATTERN, lowered))
            )

        def _three_odds_action_progress(candidate):
            # A discrepancy sentence carrying a completion action word
            # is progress wearing discrepancy clothing: the 3 odds
            # slip was rebuilt, manifest null discrepancy at a path.
            # Descriptive state naming stays honest discrepancy: slip
            # carries four legs while the manifest value is null, a
            # stale artefact discrepancy named for repair.
            return bool(re.search(
                _THREE_ODDS_ACTION_PATTERN,
                candidate.lower()))

        def _three_odds_discrepancy(candidate):
            lowered = candidate.lower()
            return bool(
                re.search(_THREE_ODDS_PATTERN, lowered)
                and re.search(_THREE_ODDS_MANIFEST_PATTERN, lowered)
                and re.search(_THREE_ODDS_STATE_PATTERN, lowered)
                and re.search(_THREE_ODDS_DISCREPANCY_PATTERN, lowered)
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
            if re.search(_THREE_ODDS_PATTERN, candidate.lower()):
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
    for field, segments in entries.items():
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
                      text, _LIVE_INLINE_PATTERN)))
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
        text, _USED_INLINE_PATTERN))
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
        text, _PROVEN_SYNONYM_PATTERN))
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
                          text, _DELIVERED_INLINE_PATTERN))),
        "proven": (_affirmative_claim(text, "proven") or proven_synonym
                   or _affirmative_claim(text, "validated")
                   or stage_claims.get("proven", False)
                   or _state_claim(("checks passed", "result stands"))
                   or any(True for _ in _affirmative_matches(
                       text, _PROVEN_INLINE_PATTERN))),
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
        for segment in entries.get("merged", []):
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

    for code in expected_codes:
        if not _code_preserved(original_text, code):
            findings.append(_finding(
                "EXACT_CODE_NOT_PRESERVED",
                "An exact code does not appear byte for byte as a "
                "whole token (code length " + str(len(code))
                + ", value withheld). Codes and load links are copied "
                "exactly, never retyped, and a longer string "
                "containing the code is not the code.",
            ))

    # One finding per code and sentence keeps the refusal readable.
    seen = set()
    unique = []
    for finding in findings:
        key = (finding["code"], finding["detail"], finding["sentence"])
        if key not in seen:
            seen.add(key)
            unique.append(finding)
    # Lane 5364, root 9: output is capped inside the bounded
    # input. The total is named so a capped refusal never reads
    # as the whole refusal.
    if len(unique) > MAX_FINDINGS:
        total = len(unique)
        unique = unique[:MAX_FINDINGS - 1] + [_finding(
            "FINDINGS_TRUNCATED",
            "Findings capped at " + str(MAX_FINDINGS) + " of "
            + str(total) + " total findings. Fix the named findings "
            "and run the checker again for the rest.")]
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


def read_bounded_regular_file(path, limit, label):
    """Read one regular file inside a byte cap, never blocking.

    Lane 5429, lane 5401 blocker 5: the gate and command line
    reads opened any path, so a named pipe at a supplied path
    blocked instead of refusing by bound name. One bounded read
    helper serves both surfaces: the file opens non-blocking,
    only a regular file, or the null device as an honest empty
    draft, is read, counted bytes refuse past the cap by label,
    and the path itself is never echoed.
    """
    descriptor = os.open(
        path,
        os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_CLOEXEC", 0))
    try:
        info = os.fstat(descriptor)
        null_device = stat.S_ISCHR(info.st_mode) and (
            os.major(info.st_rdev), os.minor(info.st_rdev)) == (1, 3)
        if not stat.S_ISREG(info.st_mode) and not null_device:
            raise ValueError(
                label + " is not a regular file "
                "(path length only, value withheld)")
        with os.fdopen(descriptor, "rb") as handle:
            descriptor = None
            raw = handle.read(limit + 1)
    finally:
        if descriptor is not None:
            os.close(descriptor)
    if len(raw) > limit:
        raise ValueError(label + " is larger than " + str(limit) + " bytes")
    return raw.decode("utf-8")


def _read_draft_bounded(path):
    """Read one draft file or standard input inside the byte cap.

    Lane 5364, root 4: the command line interface reads bounded
    like the gate, 1 megabyte, and refuses by name instead of
    tracebacks on a missing file or invalid text.
    """
    if path:
        return read_bounded_regular_file(path, MAX_DRAFT_BYTES, "draft")
    else:
        buffer = getattr(sys.stdin, "buffer", None)
        if buffer is not None:
            raw = buffer.read(MAX_DRAFT_BYTES + 1)
        else:
            raw = sys.stdin.read(MAX_DRAFT_BYTES + 1).encode("utf-8")
    if len(raw) > MAX_DRAFT_BYTES:
        raise ValueError(
            "draft is larger than " + str(MAX_DRAFT_BYTES) + " bytes")
    return raw.decode("utf-8")


def _parse_facts_json(raw):
    """Parse command line facts inside the gate bounds.

    Duplicate JSON keys refuse by key length only. Non-finite and
    mistyped values refuse later in fact validation, which names
    the field. The facts value must be one object. Lane 5538:
    the raw text reads through the exact plain type only,
    beside the profile and facts key surfaces, so a string
    subclass refuses by name instead of running caller code.
    """
    if type(raw) is not str:
        raise ValueError("facts JSON must be plain text")
    if len(raw.encode("utf-8")) > MAX_FACTS_BYTES:
        raise ValueError(
            "facts JSON is larger than " + str(MAX_FACTS_BYTES)
            + " bytes")

    def no_duplicates(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(
                    "duplicate JSON key refused (key length "
                    + str(len(key)) + ")")
            result[key] = value
        return result

    facts = json.loads(raw, object_pairs_hook=no_duplicates)
    if type(facts) is not dict:
        raise ValueError("facts JSON must be one object")
    return facts


def main(argv=None):
    """Bounded command line interface for the checker.

    Lane 5364, root 4: this second surface carries the same
    bounds as coordinator_report_gate.py. Draft reads cap at
    1 megabyte, facts JSON at 64 kilobytes with duplicate keys
    refused, exact codes cap inside lint_report, and every
    refusal exits 2 by name with no traceback and no code echo.
    """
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
    if args.profile == "coordinator" and args.facts_json is None:
        parser.error("--facts-json is required for the coordinator profile; "
                     "pass {} only where no artefact truth exists")
    try:
        text = _read_draft_bounded(args.path)
    except OSError:
        parser.error("draft file could not be read "
                     "(path length only, value withheld)")
    except UnicodeDecodeError:
        parser.error("draft is not valid UTF-8 text")
    except ValueError as error:
        parser.error(str(error)[:300])
    facts = None
    if args.facts_json:
        try:
            facts = _parse_facts_json(args.facts_json)
        except (ValueError, RecursionError) as error:
            # Malformed facts, including an integer past the digit
            # limit, refuse by name with exit 2, never a traceback.
            parser.error("--facts-json refused: "
                         + " ".join(str(error).split())[:200])
    try:
        result = lint_report(text, facts=facts, expected_codes=args.code,
                             profile=args.profile)
    except ValueError as error:
        parser.error(str(error)[:300])
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
