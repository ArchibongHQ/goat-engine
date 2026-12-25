#!/usr/bin/env python3
"""S7 plan-first brief lint slice. Lane 239, repaired lane 277, 25 Dec 2026.

This slice must never be run alone as a dispatch pass. The combined
dispatch_lint.py joins this slice with the S1 registry slice, and only
the combined result may clear a brief for spawn. A pass here proves
brief completeness shape only.

A dispatchable brief carries all of these:
- a Lane line naming the lane number
- exactly one Plan line naming this lane saved plan, BRIEF.md sitting
  in that same plan folder, the plan non-empty with the required
  sections, owner or folder matching the brief lane, and the cited
  registry rows and quoted words present in the plan text. The
  programme plan is not a lane plan and refuses.
- Plan-first status new. Backfilled is a historical record state for
  work that started before its plan existed; it is never a
  dispatchable brief. Every dispatch, including a replacement lane
  continuing backfilled work, is new and carries fresh proof fields.
- directive registry identifiers and Peter exact words in a quote
  block, or unknown verbatim named with its recorded substance line
- summary labelled non-authoritative where a summary appears
- five Gstack proof fields as evidence pointers: router start with
  exactly one valid Nigerian clock time and no other clock, session
  identifier as the whole field in the stricter router shape digits,
  epoch digits, eight hex, agents digest value naming the known
  digest file gstack-AGENTS.md that exists, review and telemetry
  values naming this lane record, or a check-in or record file inside
  the lane plan folder, that exists. Angle bracket placeholders
  refuse. The fields are evidence pointers, never proof by
  themselves; the coordinator spot-checks each pointer against
  Gstack state and the named file where readable.
- plan owner required, exactly one Owner line in any recognised
  shape, exact, lowercase, bullet, numbered, quote, heading, bold,
  leading space, space before the separator, or a colon, equals,
  dash, table pipe, slash, arrow, semicolon, comma or unicode
  dash separator, and its whole value
  affirmative: the brief lane naming, lane number hyphen or space
  allowed, repeated same lane
  and the named lawful trailing phrases coordinator check or
  checks, non-negotiable and no other lane only. Anyone but,
  except, other than, excluded, instead of, rather than, actual
  owner, ownership transferred, in name only, owner TBD, apart
  from and every other trailing reassignment or descriptive
  wording refuse and must be reworded to the plain shape. Exactly
  one Lane line, and required section headings exact per section
  with one distinct heading each; a mega-heading carrying every
  phrase and negated headings refuse. Every path named in a digest,
  review or telemetry value must exist and qualify, bare relative
  and hidden bare file names of any length included, so .ba and
  .a tokenise like .env; a second nonexistent path
  beside a good one refuses, and the record hint must be a whole
  name segment, so preview.md does not carry the review hint. A
  bare word with no extension and no slash is prose, not a named
  path, so it is not tokenised. Named limits: a shaped
  session inside the stated digits, epoch, eight hex shape, a digest
  symlink named gstack-AGENTS.md pointing at other content, a review
  symlink inside the plan folder pointing at an outside file, and a
  banana-checkin.md inside the plan folder all pass on shape. The
  router clock shape needs two-digit minutes, so 3:5 and a ratio
  such as 1:2 are not clock-shaped and pass; widening the shape
  would refuse lawful ratios, so that boundary is named here. These
  fields are evidence pointers the coordinator spot-checks against
  Gstack state and file content, never proof by themselves.

Lane 846 brief fields join the same slice: exactly one Owner line
naming this lane, exactly one Successor line naming a different lane
by lane number or the coordinator, a timed Nigerian dispatch stamp
that is not in the future with its fraction counted, skill names with
existing SKILL.md paths inside the named skill folder for Humanizer,
Ponytail and Security Enforcement plus QA Enforcement by path or the
exact absent-and-named wording, and Proof, Gates, Load and Halt lines
with the load ceiling, sole-heavy exact suite, halt and codes-zero
rules stated in closed vocabularies: every word token in the Load
and Halt values must sit in the closed set for that field, so
allowed, permitted, approved, may proceed, nonzero, ignore the
ceiling and every other extra or contradicting word refuses by
name, whatever words intervene. Duplicate Gstack fields, duplicate
Plan-first status lines and label variants of any plain field beside
the exact line refuse, so no field carries two values. Only
well-formed registry quote, recorded substance and artefact lines are
exempt from the banned dash and shorthand scan, and unassigned code
points read as invisible. Invalid UTF-8 in brief or plan refuses by
name. The whole brief is capped at 100000 characters, a local
checker bound and not a directive rule. Invisible-only quote text
refuses, including combining marks, variation selectors, braille
blank, Hangul and halfwidth fillers and object replacement, which is
stronger than the S1 registry helper and named as such. A closed
shorthand list and the banned em dash and en dash characters refuse
outside exact quote, recorded substance and artefact field lines.
The shorthand list is a named limit: novel shorthand is coordinator
review territory, never claimed as fully judged here.

Naming Gstack is not proof. Exit 0 slice complete, exit 2 incomplete
with every gap named.
"""
import datetime
import os
import re
import sys
import unicodedata

GSTK_FIELDS = [
    ("router start", r"gstack router start\s*:\s*(.+)"),
    ("session identifier", r"gstack session identifier\s*:\s*(.+)"),
    ("agents digest read", r"gstack agents digest read\s*:\s*(.+)"),
    ("review before finishing", r"gstack review before finishing\s*:\s*(.+)"),
    ("closing telemetry", r"gstack closing telemetry\s*:\s*(.+)"),
]
EMPTY_VALUES = ("missing", "owed", "pending", "none", "no", "not recorded",
                "unknown", "tbd")
SESSION_SHAPE = re.compile(r"^\d+-\d{9,11}-[0-9a-f]{8}$")
DIGEST_BASENAME = "gstack-AGENTS.md"
RECORD_NAME_HINTS = ("check-in", "checkin", "record", "review", "telemetry")
REQUIRED_SECTIONS = (
    "gstack proof fields",
    "peter's exact words",
    "outcome and constraints",
    "steps",
    "proof stated before work",
    "gates and peter-reserved decisions",
    "check-ins",
    "restart, compaction and replacement protocol",
    "closeout",
)
PATH_TOKEN = re.compile(r"(~/[^\s,;]+|/[^\s,;]+)")
# Bare relative file name, hidden names of any length included,
# not the basename of a slash path before it. A bare word with no
# extension and no slash is prose, not a named path, and is not
# tokenised.
BARE_FILE_TOKEN = re.compile(
    r"(?<![\w~/.-])(\.[A-Za-z][\w-]*\.[A-Za-z]{1,8}"
    r"|\.[A-Za-z][\w-]*|[A-Za-z0-9][\w-]*\.[A-Za-z]{1,8})\b")
# One Owner line in any recognised shape: exact, lowercase, bullet,
# numbered, quote, heading, bold, leading space, space before the
# separator, or a colon, equals, dash, table pipe, slash, arrow,
# semicolon, comma or unicode dash separator all count as the
# owner line, so a formatted second line is a duplicate, never
# invisible beside the exact line the replay record binds.
_LABEL_SEPARATOR = r"(?:[:=|/;,]|->|=>|--?(?!>)|[\u2010-\u2015\u2212])"
OWNER_LINE = re.compile(
    r"^\s*(?:>\s*)?(?:#{1,6}\s*)?(?:[-*+]\s*|\d+[.)]\s*)?(?:\|\s*)?"
    r"(?:\*\*|__)?owner(?:\*\*|__)?\s*" + _LABEL_SEPARATOR +
    r"\s*(.*?)\s*\|?\s*$",
    re.IGNORECASE)


def _owner_affirmative(owner, lane):
    """Whole owner value affirmative for this lane, nothing else.

    Plain lane naming, repeated same lane and the named lawful
    trailing phrases coordinator check or checks, non-negotiable
    and no other lane pass. Trailing reassignment, placeholder,
    apart-from and descriptive wording refuse.
    """
    segment = (rf"(?:lane[\s-]*{lane}|coordinator checks?"
               r"|non-?negotiable|no other lane)")
    shape = (rf"lane[\s-]*{lane}"
             rf"(?:\s*(?:,|;|\band\b|\bwith\b)?\s*{segment})*\.?")
    return re.fullmatch(shape, owner.strip(), re.IGNORECASE) is not None


def _field(lines, label):
    prefix = label + ":"
    for line in lines:
        if line.startswith(prefix):
            return line[len(prefix):].strip()
    return None


def _named_paths_in(value):
    paths = []
    for token in PATH_TOKEN.findall(value or ""):
        path = os.path.expanduser(token.rstrip(".,)"))
        if path not in paths:
            paths.append(path)
    for token in BARE_FILE_TOKEN.findall(value or ""):
        if token not in paths:
            paths.append(token)
    return paths


def _existing_paths_in(value):
    return [path for path in _named_paths_in(value) if os.path.isfile(path)]


def _has_record_hint(basename):
    segments = [part for part in re.split(r"[-_.]", basename.lower()) if part]
    if any(hint in segments for hint in RECORD_NAME_HINTS):
        return True
    return any(segments[i:i + 2] == ["check", "in"]
               for i in range(len(segments) - 1))


def _existing_path_in(value):
    paths = _existing_paths_in(value)
    return paths[0] if paths else None


def _brief_lane(text, lines):
    # Exact Lane line only. A Lane title is not a Lane line (lane 285).
    value = _field(lines, "Lane")
    if value and re.fullmatch(r"\d+", value):
        return value
    return None


def _plan_problems(text, lines, brief_path):
    problems = []
    plan_lines = [line for line in lines if line.startswith("Plan:")]
    if not plan_lines:
        return ["no Plan line in brief, an example path elsewhere does not bind a plan"], None
    if len(plan_lines) > 1:
        problems.append("more than one Plan line in brief, exactly one binds the lane plan")
    value = plan_lines[0][len("Plan:"):].strip()
    if not re.fullmatch(r"(~/\S+|/\S+)/PLAN\.md", value):
        problems.append(f"Plan line must name one saved plan path ending PLAN.md, got: {value!r}")
        return problems, None
    plan_path = os.path.expanduser(value)
    lane = _brief_lane(text, lines)
    if not lane:
        problems.append("no Lane line naming the lane number, plan cannot be bound to this lane")
    if not os.path.isfile(plan_path):
        problems.append(f"saved plan path does not exist on disk: {plan_path}")
        return problems, plan_path
    try:
        with open(plan_path, encoding="utf-8") as f:
            plan_text = f.read()
    except (OSError, UnicodeDecodeError) as error:
        problems.append(
            "saved plan unreadable, not valid utf-8 text, dispatch "
            f"refuses by name: {plan_path}: {error}")
        return problems, plan_path
    if not plan_text.strip():
        problems.append(f"saved plan is empty: {plan_path}")
        return problems, plan_path
    plan_dir = os.path.dirname(plan_path)
    folder_lane = re.search(r"lane(\d+)", os.path.basename(plan_dir))
    if not folder_lane:
        problems.append(
            "plan folder names no lane, the programme plan is not a lane plan: "
            f"{plan_path}")
    elif lane and folder_lane.group(1) != lane:
        problems.append(
            f"plan belongs to lane {folder_lane.group(1)} but brief is lane {lane}: "
            f"{plan_path}")
    plan_lines = plan_text.splitlines()
    owner_matches = [match for match in
                     (OWNER_LINE.match(line) for line in plan_lines) if match]
    if len(owner_matches) > 1:
        problems.append(
            "more than one Owner line in saved plan, exactly one names "
            "the owning lane in any recognised shape: "
            f"{[match.group(0) for match in owner_matches]!r}")
    owner = owner_matches[0].group(1).strip() if owner_matches else ""
    if len(owner) > 4 and ((owner.startswith("**") and owner.endswith("**"))
                           or (owner.startswith("__")
                               and owner.endswith("__"))):
        owner = owner[2:-2].strip()
    if not owner:
        problems.append(
            f"saved plan has no Owner line naming lane {lane or 'unknown'}, "
            "owner is required and folder match alone does not bind the plan")
    elif lane and not _owner_affirmative(owner, lane):
        problems.append(
            f"plan owner does not name lane {lane} exactly, "
            "affirmatively as the whole value and no other lane, "
            f"reword to the plain shape: {owner!r}")
    headings = [m.group(1).strip().lower().rstrip(".:")
                for m in re.finditer(r"^#{1,6}\s+(.+)$", plan_text, re.MULTILINE)]
    used_headings = set()
    for section in REQUIRED_SECTIONS:
        matched = None
        for index, heading in enumerate(headings):
            if index in used_headings:
                continue
            if heading == section or (
                    heading.startswith(section)
                    and heading[len(section):len(section) + 1] in (":", "-", "(")):
                matched = index
                break
        if matched is None:
            problems.append(f"saved plan misses required section heading: {section}")
        else:
            used_headings.add(matched)
    cited = []
    for match in re.finditer(r"^Registry rows:\s*(.+)$", text, re.MULTILINE):
        cited.extend(re.findall(r"D\d+", match.group(1)))
    for rid in cited:
        if not re.search(rf"\b{rid}\b", plan_text):
            problems.append(f"registry row {rid} cited in brief is absent from the saved plan")
    for match in re.finditer(
            r'^> \[(D\d+) (exact|partial|verbatim unknown)\] ?(.*)$', text, re.MULTILINE):
        rid, kind, payload = match.group(1), match.group(2), match.group(3).strip()
        quoted = re.match(r'"([^"]+)"', payload)
        if kind in ("exact", "partial") and quoted and quoted.group(1) not in plan_text:
            problems.append(
                f"{rid} quoted words in brief are absent from the saved plan, "
                "plan and brief must carry the same exact words")
        if kind == "verbatim unknown":
            substance = [line for line in lines
                         if line.startswith(f"Recorded substance ({rid}, not Peter words):")]
            if substance and substance[0] not in plan_text.splitlines():
                problems.append(
                    f"{rid} recorded substance line in brief is absent from the saved plan")
    if brief_path is None:
        problems.append(
            "brief path unknown, dispatch requires BRIEF.md inside the plan folder")
    else:
        brief_abs = os.path.abspath(os.path.expanduser(brief_path))
        if os.path.basename(brief_abs) != "BRIEF.md":
            problems.append(f"brief file must be named BRIEF.md, got: {brief_abs}")
        if os.path.dirname(brief_abs) != os.path.abspath(plan_dir):
            problems.append(
                f"brief must sit in the plan folder {plan_dir}, got: {brief_abs}")
    return problems, plan_path


def _gstack_problems(text, plan_dir=None, lane=None):
    problems = []
    values = {}
    for name, pattern in GSTK_FIELDS:
        matches = list(re.finditer(pattern, text, re.IGNORECASE))
        if not matches:
            problems.append(f"gstack proof field absent: {name}")
            continue
        if len(matches) > 1:
            problems.append(
                f"gstack proof field {name} must appear exactly once "
                f"in brief, found {len(matches)}, duplicate evidence "
                "pointers refuse")
            continue
        match = matches[0]
        value = match.group(1).strip().rstrip(".")
        values[name] = value
        if "<" in value or ">" in value:
            problems.append(
                f"gstack proof field is a template placeholder, not evidence: {name}")
        elif not value or value.lower().startswith(EMPTY_VALUES):
            problems.append(f"gstack proof field has no evidence: {name}")
    router = values.get("router start", "")
    clocks = re.findall(r"\b(\d{1,3}):(\d{2})(\s*WAT\b)?", router,
                        re.IGNORECASE)
    if router and not (len(clocks) == 1 and clocks[0][2]
                       and int(clocks[0][0]) <= 23 and int(clocks[0][1]) <= 59):
        problems.append(
            "gstack router start must carry exactly one valid Nigerian "
            "clock time of the router run and no other clock, "
            f"got: {router!r}")
    session = values.get("session identifier", "")
    if session and not SESSION_SHAPE.fullmatch(session.rstrip(".,")):
        problems.append(
            "gstack session identifier must be the whole field in the router "
            "shape digits-epoch digits-eight hex, "
            f"got: {session!r}")
    digest = values.get("agents digest read", "")
    if digest:
        paths = _named_paths_in(digest)
        named = bool(paths) and all(
            os.path.isfile(path)
            and os.path.basename(path) == DIGEST_BASENAME for path in paths)
        if not named:
            problems.append(
                "gstack agents digest read must name the digest file "
                f"{DIGEST_BASENAME} that exists, got: {digest!r}")
    for name in ("review before finishing", "closing telemetry"):
        value = values.get(name, "")
        if not value:
            continue
        paths = _named_paths_in(value)

        def qualifies(path):
            if not os.path.isfile(path):
                return False
            basename = os.path.basename(path)
            inside = bool(plan_dir and
                          os.path.commonpath([os.path.abspath(path),
                                              os.path.abspath(plan_dir)])
                          == os.path.abspath(plan_dir))
            if inside and (basename == "PLAN.md"
                           or _has_record_hint(basename)):
                return True
            return bool(lane and re.fullmatch(
                rf"lane{lane}[-.].*\.md", basename))

        if not paths or not all(qualifies(path) for path in paths):
            problems.append(
                f"gstack {name} must name this lane {lane or 'unknown'} "
                "record, or a check-in or record file inside the lane "
                f"plan folder, that exists, got: {value!r}")
    return problems


MAX_BRIEF_CHARS = 100000
SHORTHAND = ("asap", "wip", "eta", "fyi", "btw", "pls", "tbd",
             "approx", "misc", "etc")
_INVISIBLE_EXTRA = frozenset(
    "\u034f\u180e\u115f\u1160\u17b4\u17b5\u2800\u3164\uffa0\ufffc")
_NIGERIAN_OFFSET = datetime.timezone(datetime.timedelta(hours=1))
_DISPATCH_STAMP = re.compile(
    r"^(\d{4}-\d{2}-\d{2})(?:T| |, )(\d{2}):(\d{2})"
    r"(?::(\d{2})(?:\.(\d+))?)?"
    r"(?: (?:WAT|Nigerian time|Africa/Lagos)| ?\+01(?::00|00)?)$")


def _has_visible_content(value):
    for char in value or "":
        if char.isspace() or char in _INVISIBLE_EXTRA:
            continue
        if unicodedata.category(char) in ("Cf", "Mn", "Me", "Cn"):
            continue
        return True
    return False


def _label_variant_count(lines, label):
    """Count label lines in any recognised shape, exact included.

    Bullet, numbered, quote, heading, bold, lowercase and colon,
    equals, dash, table pipe, slash, arrow, semicolon, comma or
    unicode dash separator shapes all count, so a formatted second
    line is a duplicate, never invisible beside the exact line the
    replay record binds.
    """
    pattern = re.compile(
        r"^\s*(?:>\s*)?(?:#{1,6}\s*)?(?:[-*+]\s*|\d+[.)]\s*)?"
        r"(?:\|\s*)?(?:\*\*|__)?" + re.escape(label) +
        r"(?:\*\*|__)?\s*" + _LABEL_SEPARATOR,
        re.IGNORECASE)
    return sum(1 for line in lines if pattern.match(line))


def _single_field(lines, label, problems):
    values = [line[len(label) + 1:].strip() for line in lines
              if line.startswith(label + ":")]
    variants = _label_variant_count(lines, label)
    if len(values) != 1 or variants != 1:
        problems.append(
            f"{label.lower()} field must appear exactly once in brief "
            f"in the exact shape with no label variant beside it, "
            f"found {len(values)} exact and {variants} in any shape")
        return None
    return values[0]


def _plain_field_problems(lines, lane):
    problems = []
    owner = _single_field(lines, "Owner", problems)
    if owner is not None and not (
            lane and _owner_affirmative(owner, lane)):
        problems.append(
            f"owner field must name lane {lane or 'unknown'} exactly "
            f"and affirmatively, got: {owner!r}")
    successor = _single_field(lines, "Successor", problems)
    if successor is not None:
        match = re.fullmatch(r"lane[\s-]*(\d+)", successor, re.IGNORECASE)
        if successor.lower() != "coordinator" and not (
                match and lane and int(match.group(1)) != int(lane)):
            problems.append(
                "successor field must name a different lane or the "
                f"coordinator, got: {successor!r}")
    stamp = _single_field(lines, "Dispatch stamp", problems)
    if stamp is not None:
        match = _DISPATCH_STAMP.match(stamp)
        valid = False
        if match:
            try:
                day = datetime.date.fromisoformat(match.group(1))
                moment = datetime.datetime(
                    day.year, day.month, day.day,
                    int(match.group(2)), int(match.group(3)),
                    int(match.group(4) or 0), tzinfo=_NIGERIAN_OFFSET)
                fraction = match.group(5) or ""
                if fraction:
                    micros = int((fraction + "000000")[:6])
                    if len(fraction) > 6 and int(fraction[6:]):
                        micros += 1
                    moment += datetime.timedelta(microseconds=micros)
                valid = moment <= datetime.datetime.now(_NIGERIAN_OFFSET)
            except ValueError:
                valid = False
        if not valid:
            problems.append(
                "dispatch stamp must read a real timed Nigerian stamp, "
                "WAT, Nigerian time, Africa/Lagos or +01, not in the "
                f"future, got: {stamp!r}")
    skills = _single_field(lines, "Skills", problems)
    if skills is not None:
        for name, slug in (("Humanizer", "humanizer"),
                           ("Ponytail", "ponytail"),
                           ("Security Enforcement",
                            "security-enforcement")):
            named = re.search(
                rf"{re.escape(name)}\s+(\S+/SKILL\.md)", skills)
            path = os.path.expanduser(named.group(1)) if named else ""
            if not named or not os.path.isfile(path) or \
                    os.path.basename(os.path.dirname(path)) != slug:
                problems.append(
                    f"skills field must name {name} with an existing "
                    f"SKILL.md path inside the {slug} skill folder")
        qa = re.search(r"QA Enforcement\s+(\S+/SKILL\.md)", skills)
        qa_path = os.path.expanduser(qa.group(1)) if qa else ""
        if "QA Enforcement absent, named" not in skills and not (
                qa and os.path.isfile(qa_path)
                and os.path.basename(os.path.dirname(qa_path))
                == "qa-enforcement"):
            problems.append(
                "skills field must name QA Enforcement with an existing "
                "SKILL.md path or the exact absent, named wording")
    for label in ("Proof", "Gates"):
        value = _single_field(lines, label, problems)
        if value is not None and (
                not _has_visible_content(value)
                or value.lower().startswith(EMPTY_VALUES)
                or "<" in value or ">" in value):
            problems.append(
                f"{label.lower()} field must state real {label.lower()} "
                "before work, not a placeholder or missing marker")
    load = _single_field(lines, "Load", problems)
    if load is not None and not _load_value_lawful(load):
        problems.append(
            "load field must state targeted work while load1 is "
            "below 8 and the exact suite sole heavy with two "
            "workers, built only from the closed load clauses "
            "with no extra, reordered or contradicting words")
    halt = _single_field(lines, "Halt", problems)
    if halt is not None and not _halt_value_lawful(halt):
        problems.append(
            "halt field must state halt stands, codes zero, and no "
            "merge, booking or delivery, built only from the "
            "closed halt clauses with no extra, reordered or "
            "contradicting words")
    return problems


# Exact clause grammar for the Load and Halt values. Token
# membership alone judged no word order, so codes not zero, not
# halt, never halt and no ceiling passed beside the lawful phrases
# using only allowed tokens, and a contradiction word in non-ASCII
# letters produced no token at all. The value must now be built
# from named lawful clauses in order: every comma or semicolon
# clause must match a closed clause shape below, negation binds
# only the action list it opens, a repeated negated action refuses,
# and any non-ASCII letter refuses. Allowed, permitted, approved,
# may proceed, nonzero, ignore the ceiling and every other extra,
# reordered or contradicting clause refuses by field name, with no
# token echoed. A lawful value that needs a new clause extends the
# grammar in code, in review, never by brief wording alone.
_HALT_ACTIONS = frozenset((
    "merge", "booking", "delivery", "generation", "job change",
    "job changes", "push", "live", "board", "sending", "deliver",
    "book", "mint", "enable", "disable", "freeze", "ruling",
    "claim", "reliance", "launch", "query", "grade", "tracker",
    "write", "edit", "dispatch", "job", "jobs", "change",
    "changes", "send", "enablement",
))
_HALT_CLAUSES = frozenset((
    "halt stands",
    "codes zero",
    "matrix approvals foreign binder finality separate",
    "matrix approvals foreign binder finality separate pending",
    "matrix and approvals untouched",
    "foreign binder paths untouched",
    "finality separate",
    "finality approval separate",
    "finality approval pending",
    "peter lift required",
    "peter lift reserved",
    "peter halt lift required",
    "synthetic artefacts only",
    "synthetic only",
    "no real dispatch",
))
_LOAD_CLAUSES = frozenset((
    "targeted tests only while load1 is below 8",
    "targeted work only while load1 is below 8",
    "targeted tests only while load1 below 8",
    "targeted work only while load1 below 8",
    "light lanes only while load1 is below 8",
    "static review only while load1 is below 8",
    "exact suite sole heavy with two workers",
    "exact suite sole heavy two workers",
    "exact suite sole-heavy with two workers",
    "no other competing process",
    "no other competing processes",
    "execution deferred by name",
    "targeted tests only",
    "static review only",
))


def _clauses(value):
    if any(ord(char) > 127 and char.isalpha() for char in value):
        return None
    clauses = []
    for part in re.split(r"[,;]", value.lower()):
        clause = " ".join(part.split()).strip(" .")
        if not clause:
            return None
        clauses.append(clause)
    return clauses


def _action_list(clause):
    """Action names in one negated-list clause, or None.

    A clause is a sequence of closed action names joined by and,
    or, or a space. Word order is exact: a negator or any other
    word inside the clause makes it no action list at all.
    """
    words = clause.split()
    actions = []
    index = 0
    while index < len(words):
        if words[index] in ("and", "or"):
            if not actions:
                return None
            index += 1
            if index >= len(words):
                return None
            continue
        pair = " ".join(words[index:index + 2])
        if pair in _HALT_ACTIONS:
            actions.append(pair)
            index += 2
        elif words[index] in _HALT_ACTIONS:
            actions.append(words[index])
            index += 1
        else:
            return None
    return actions or None


def _halt_value_lawful(value):
    clauses = _clauses(value)
    if clauses is None:
        return False
    seen = set()
    negated = []
    list_open = False
    for clause in clauses:
        if clause in _HALT_CLAUSES:
            if clause in seen:
                return False
            seen.add(clause)
            list_open = False
            continue
        if clause.startswith("no "):
            actions = _action_list(clause[3:])
            if actions is None:
                return False
            negated.extend(actions)
            list_open = True
            continue
        if list_open:
            actions = _action_list(clause)
            if actions is not None:
                negated.extend(actions)
                continue
        return False
    if len(negated) != len(set(negated)):
        return False
    return ("halt stands" in seen and "codes zero" in seen
            and {"merge", "booking", "delivery"} <= set(negated))


def _load_value_lawful(value):
    clauses = _clauses(value)
    if clauses is None:
        return False
    if len(clauses) != len(set(clauses)):
        return False
    if not all(clause in _LOAD_CLAUSES for clause in clauses):
        return False
    return (any("load1" in clause and "below 8" in clause
                for clause in clauses)
            and any(clause.startswith("exact suite sole")
                    for clause in clauses))


def _writing_problems(text, lines):
    problems = []
    if len(text) > MAX_BRIEF_CHARS:
        problems.append(
            f"brief exceeds the {MAX_BRIEF_CHARS} character cap, "
            f"got {len(text)} characters")
    for match in re.finditer(
            r'^> \[(D\d+) (exact|partial)\] "([^"]*)"', text,
            re.MULTILINE):
        if not _has_visible_content(match.group(3)):
            problems.append(
                f"{match.group(1)} quoted words are invisible-only "
                "text, visible exact words are required")
        if len(match.group(3)) > MAX_BRIEF_CHARS:
            problems.append(
                f"{match.group(1)} quoted words exceed the "
                f"{MAX_BRIEF_CHARS} character cap")
    exempt = re.compile(
        r"^> \[D\d+ (exact|partial|verbatim unknown)\]"
        r"|^Recorded substance \(D\d+, not Peter words\):"
        r"|^Artefact field \(D\d+\):")
    for line in lines:
        if exempt.match(line):
            continue
        if "\u2014" in line or "\u2013" in line:
            problems.append(
                "banned dash character in brief prose outside an exact "
                "quote, recorded substance or artefact field line")
            break
    prose = "\n".join(
        line for line in lines if not exempt.match(line))
    for word in SHORTHAND:
        if re.search(rf"\b{word}\b", prose, re.IGNORECASE):
            problems.append(
                f"shorthand {word.upper()} in brief prose, write the "
                "full words so the brief needs no decoding")
    return problems


def lint_brief(text, brief_path=None):
    problems = []
    lines = text.splitlines()
    status = _field(lines, "Plan-first status")
    if _label_variant_count(lines, "Plan-first status") != 1:
        problems.append(
            "plan-first status field must appear exactly once in "
            "brief in the exact shape with no label variant beside it")
    if status == "backfilled":
        problems.append(
            "Plan-first status backfilled is a historical record state, never a "
            "dispatchable brief; every dispatch including replacement is new "
            "with fresh proof fields")
    elif status != "new":
        problems.append("Plan-first status: must read 'new' for dispatch")
    if _label_variant_count(lines, "Lane") > 1:
        problems.append(
            "more than one Lane line in brief in any label shape, "
            "exactly one names the lane")
    plan_problems, plan_path = _plan_problems(text, lines, brief_path)
    problems.extend(plan_problems)
    if not re.search(r"^Registry rows:.*\bD\d+\b", text, re.MULTILINE):
        problems.append("no directive registry identifier in brief")
    if not re.search(r'^> \[D\d+ (exact|partial|verbatim unknown)\]', text, re.MULTILINE):
        problems.append("no registry quote block and unknown verbatim not named")
    if "summary" in text.lower() and "Summary (non-authoritative):" not in text:
        problems.append("summary present without the exact non-authoritative label")
    problems.extend(_gstack_problems(
        text, os.path.dirname(plan_path) if plan_path else None,
        lane=_brief_lane(text, lines)))
    problems.extend(_plain_field_problems(lines, _brief_lane(text, lines)))
    problems.extend(_writing_problems(text, lines))
    return problems


def main(argv):
    if len(argv) != 2:
        print("usage: plan_brief_lint.py <brief-file>")
        print("S7 slice only, never a dispatch pass alone; run dispatch_lint.py")
        return 2
    try:
        with open(argv[1], encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as error:
        print("BRIEF INCOMPLETE, S7 slice only, never a dispatch pass alone")
        print(f"- brief unreadable, not valid utf-8 text, dispatch "
              f"refuses by name: {error}")
        return 2
    problems = lint_brief(text, brief_path=argv[1])
    if problems:
        print("BRIEF INCOMPLETE, S7 slice only, never a dispatch pass alone")
        for problem in problems:
            print(f"- {problem}")
        return 2
    print("S7 SLICE COMPLETE, never a dispatch pass alone; run dispatch_lint.py")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
