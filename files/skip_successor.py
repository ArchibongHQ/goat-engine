"""Skip successor checker, coordinator proof tool, lane 1138.

Judges one skip successor record, schema skip-successor-1, on
synthetic or cached inputs. The skip register artefact
(docs/qa-skip-register.md) is not a gate: nothing in the shipping
set reads it, and a clean register never proves skipped work was
done. This checker is the successor shape that a wired caller will
judge beside the halt record before any generation is called
shippable. Until that caller exists and refuses a bad record while
passing a clean one through the same path, this module claims no
gate, no nightly green, and no launch proof.

Rules carried from lanes 905 and 969, hardened by lane 1148
after the lane 1141 review:
- UNKNOWN is never truth. A row whose result reads unknown is
  unjudged, never skipped and never passed. A failed or warned
  row refuses by name; no lawful warn rule exists here. A row
  with UNKNOWN owner or expiry refuses by name, placeholder
  variants included wherever the placeholder word sits in an
  identity field, combining-mark and dotted forms included;
  reason text keeps first-token judgement. The tool invents
  no names. Expiry sits at
  most ninety days after the board date.
- Owner, producer, and evaluator stay pairwise separate after
  one canonical form, in the header and on every row. Row
  evaluator, check identity, and reason must be named.
  Self-evaluation refuses.
- Flag currency is read at the settled head or it refuses. The
  expected set is the canonical set named by the caller
  contract; the flag set read must equal it, and a missing flag
  or a ninth flag appearing after the fact refuses.
- Both flag modes run on the one settled head, ran above zero,
  never every test skipped, with matching counts, boundary
  strips equal to the expected set, and real and wrapper exits
  recorded separately. Wrapper zero beside a real nonzero exit
  refuses. Hostile shapes refuse by name, never crash.
- Grants are fixed false. This checker can refuse; it can never
  grant a board, a booking, a delivery, or a halt lift.

The pure core opens no file and reads no clock, environment,
network, or subprocess. rows_from_register parses register text
handed to it; it does not read the register itself.
"""

import re
import unicodedata
from datetime import date, timedelta

SCHEMA_VERSION = "skip-successor-1"
RESULT_WORDS = ("pass", "warn", "skip", "unknown", "fail")
RECORD_FIELDS = {"schema", "board_date", "settled_head", "producer",
                 "owner", "evaluator", "expected_flags", "rows",
                 "flag_currency", "modes"}
ROW_FIELDS = {"check_id", "result", "reason", "owner", "evaluator",
              "expiry"}
CURRENCY_FIELDS = {"read_at_head", "flags"}
MODE_FIELDS = {"head", "ran", "skipped", "real_exit",
               "wrapper_exit", "strips"}
MODE_NAMES = ("flag_on", "flag_off")
GRANTS = {"board": False, "booking": False, "delivery": False,
          "halt_lift": False}
_HEAD = re.compile(r"^[0-9a-f]{40}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# Caller contract: the wired caller names this canonical expected
# flag set before the run, in this order. A record naming any
# other set refuses; flag currency and boundary strips bind to it.
CANONICAL_EXPECTED_FLAGS = (
    "GOAT_PHASE1_NEW_FAMILIES", "GOAT_PHASE2_STORY_FIRST",
    "GOAT_PHASE3_EDGE_GATE", "GOAT_PHASE4_PRICE_BLIND_RANKING",
    "GOAT_PHASE5_VERIFIER_FOLDIN", "GOAT_PHASE7_OBJECTIVE",
    "GOAT_BATCHC_CORNERS_NB", "GOAT_D42_NON_SENIOR_EXCLUSION")
# Adopted standard: a skip row expiry sits at most ninety days
# after the board date. Further out is not an expiry, it is a
# permanent skip wearing a date.
MAX_EXPIRY_DAYS = 90
_PLACEHOLDER_WORDS = {"unknown", "tbd", "n/a", "na", "none",
                      "null", "unset", "pending", "unassigned",
                      "to be named", "to be decided"}
_PLACEHOLDER_LANE = re.compile(r"\blane[-_ ]?\d+\b")
_PLACEHOLDER_PHRASES = ("to be named", "to be decided", "n/a")
_PLACEHOLDER_COMPACT = {re.sub(r"[^a-z0-9]+", "", word)
                        for word in _PLACEHOLDER_WORDS}


def _canonical(value):
    """One form for every identity judgement.

    Format characters and combining marks drop, case folds,
    whitespace collapses, and surrounding punctuation strips,
    so UNKNOWN variants, spacing variants, case variants, and
    combining-mark variants judge as one identity.
    """
    if not isinstance(value, str):
        return ""
    kept = "".join(char for char in unicodedata.normalize(
                       "NFKD", value)
                   if unicodedata.category(char) != "Cf"
                   and not unicodedata.category(char).startswith("M"))
    folded = " ".join(kept.casefold().split())
    return folded.strip(" .()[]{}<>\"'`*_#-:;,|/\\")


def _compact(text):
    return re.sub(r"[^a-z0-9]+", "", text)


def _is_placeholder(value, reason=False):
    canon = _canonical(value)
    if not canon or canon in _PLACEHOLDER_WORDS:
        return True
    if _compact(canon) in _PLACEHOLDER_COMPACT:
        return True
    def dressed(text):
        return re.sub(r"\d+$", "", _compact(text)) \
            in _PLACEHOLDER_COMPACT

    def joined(tokens):
        # One token stream for every dress judgement: trailing
        # digits strip from each token first, then a run of
        # single letters joins into one token, so t b d2 and
        # t o be named judge as tbd and to be named. Each dress
        # alone already refused; worn together they evaded
        # because the run broke at the letter-plus-digit token
        # and phrase matching never joined single letters.
        out = []
        run = ""
        for token in tokens + [""]:
            stripped = re.sub(r"\d+$", "", token)
            if len(stripped) == 1 and stripped.isalpha():
                run += stripped
                continue
            if run:
                out.append(run)
                run = ""
            if stripped:
                out.append(stripped)
        return out

    tokens = [token for token in re.split(r"[^a-z0-9]+", canon)
              if token]
    if reason:
        # Reason text keeps first-token judgement, so a lawful
        # reason mentioning a pending fix later still passes.
        # The opening token judges in the same dress as an
        # identity token: trailing digits stripped, and a
        # single-letter run at the start joined, so tbd2 and
        # u n k n o w n opening a reason refuse like plain tbd.
        first = re.split(r"[\s\-_/]+", canon, maxsplit=1)[0]
        words = canon.split(" ")
        opening_tokens = joined(tokens)
        opening = " ".join(opening_tokens)
        return first in _PLACEHOLDER_WORDS \
            or dressed(words[0]) \
            or (bool(opening_tokens)
                and dressed(opening_tokens[0])) \
            or any(opening == phrase
                   or opening.startswith(phrase + " ")
                   for phrase in _PLACEHOLDER_PHRASES)
    # Identity fields refuse when any token is a placeholder
    # word, wherever it sits. A placeholder moved to second
    # position still means nobody is assigned, and so does one
    # wearing dots between letters, spaces between letters, or
    # a trailing digit. Each whitespace token judges by its
    # compact form with trailing digits stripped, and a run of
    # single-letter tokens judges joined. Comparison stays
    # whole-token after those normalisations, never substring,
    # so lawful names such as Unknownson keep passing.
    words = canon.split(" ")
    if any(dressed(word) for word in words):
        return True
    if any(token in _PLACEHOLDER_WORDS or dressed(token)
           for token in tokens):
        return True
    if _PLACEHOLDER_LANE.search(canon):
        return True
    # Joined form judges runs and phrases together, so a
    # placeholder wearing spaced letters and a trailing digit
    # on the last letter, or partial spacing inside a phrase
    # with a word in front, refuses like the plain form.
    joined_tokens = joined(tokens)
    if any(dressed(token) for token in joined_tokens):
        return True
    padded = " " + " ".join(joined_tokens) + " "
    return any(" " + phrase + " " in padded
               for phrase in _PLACEHOLDER_PHRASES)


def _visible(value, reason=False):
    return isinstance(value, str) \
        and not _is_placeholder(value, reason=reason)


def _exact_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _parse_date(value):
    if not isinstance(value, str) or not _DATE.match(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def rows_from_register(register_text):
    """Parse register table rows into successor row shape.

    Owner and expiry are carried exactly as written, UNKNOWN
    included, so the checker refuses them by name instead of the
    parser inventing names. Result reads unknown because the
    register records no strict result per row.
    """
    rows = []
    for line in register_text.splitlines():
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|")
                 .split("|")]
        if len(cells) != 5 or cells[0] in ("Skip site", "---") \
                or set(cells[0]) <= {"-", " "}:
            continue
        # A site is a path, wherever it lives. A future scripts
        # site with a named owner must parse, never drop silently
        # for sitting outside files and app paths.
        if "/" not in cells[0] and "UNKNOWN" not in line:
            continue
        rows.append({
            "check_id": cells[0],
            "result": "unknown",
            "reason": cells[1] or "reason not named in register",
            "owner": cells[2],
            "evaluator": "register-evaluator-unset",
            "expiry": cells[3],
        })
    return rows


def judge(record):
    """Judge one record. Returns ok, findings, counts, grants."""
    findings = []

    def refuse(code, detail):
        findings.append({"code": code, "detail": detail})

    counts = {"total": 0, "pass": 0, "warn": 0, "skip": 0,
              "unknown": 0, "fail": 0}
    if not isinstance(record, dict) \
            or set(record) != RECORD_FIELDS:
        refuse("record_fields_mismatch",
               "record must carry exactly the schema fields")
        return {"ok": False, "findings": findings, "counts": counts,
                "grants": dict(GRANTS)}
    if record["schema"] != SCHEMA_VERSION:
        refuse("schema_mismatch", "schema must be skip-successor-1")
    board_date = _parse_date(record["board_date"])
    if board_date is None:
        refuse("board_date_invalid", "board date must be a real date")
    settled_head = record["settled_head"]
    if not isinstance(settled_head, str) \
            or not _HEAD.match(settled_head):
        refuse("settled_head_invalid",
               "settled head must be a full commit hash")

    for role in ("producer", "owner", "evaluator"):
        if not _visible(record[role]):
            refuse("role_unset", role + " must be named, never UNKNOWN")
    if _canonical(record["owner"]) == _canonical(record["evaluator"]):
        refuse("owner_is_evaluator",
               "nightly owner must not evaluate its own run")
    if _canonical(record["producer"]) \
            == _canonical(record["evaluator"]):
        refuse("producer_is_evaluator",
               "register producer must not evaluate its own register")
    if _canonical(record["producer"]) == _canonical(record["owner"]):
        refuse("producer_is_owner",
               "register producer, owner, and evaluator stay "
               "pairwise separate")

    rows = record["rows"]
    if not isinstance(rows, list) or not rows:
        refuse("rows_missing", "register rows must be a nonempty list")
        rows = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != ROW_FIELDS:
            refuse("row_fields_mismatch",
                   "each row must carry exactly the schema fields")
            continue
        counts["total"] += 1
        label = row["check_id"] if isinstance(row["check_id"], str) \
            else "row with unusable check identity"
        if not _visible(row["check_id"]):
            refuse("row_check_id_unset",
                   "check identity must be named, never blank, "
                   "a placeholder, or a hostile shape")
        elif _canonical(row["check_id"]) in seen:
            refuse("row_duplicate", label)
        else:
            seen.add(_canonical(row["check_id"]))
        if not _visible(row["reason"], reason=True):
            refuse("row_reason_unset", label)
        if row["result"] not in RESULT_WORDS:
            refuse("row_result_unknown_word", label)
        else:
            counts[row["result"]] += 1
            if row["result"] == "unknown":
                refuse("unknown_unjudged",
                       label + " is unjudged, "
                       "never skipped and never passed")
            elif row["result"] == "fail":
                refuse("row_failed",
                       label + " failed; a failed record is "
                       "never clean")
            elif row["result"] == "warn":
                refuse("row_warned",
                       label + " warned; no lawful warn rule "
                       "exists in this schema, so warn refuses")
        if not _visible(row["owner"]) or not _visible(row["expiry"]):
            refuse("unknown_owner_or_expiry",
                   label + " owner and expiry must "
                   "be named by a person, never invented")
        if not _visible(row["evaluator"]):
            refuse("row_evaluator_unset", label)
        if _canonical(row["owner"]) == _canonical(row["evaluator"]):
            refuse("row_owner_is_evaluator", label)
        expiry = _parse_date(row["expiry"])
        if _visible(row["expiry"]) and expiry is None:
            refuse("row_expiry_invalid", label)
        elif expiry is not None and board_date is not None \
                and expiry < board_date:
            refuse("row_expired",
                   label + " expired before the "
                   "board date; expiry never rolls forward")
        elif expiry is not None and board_date is not None \
                and expiry > board_date + timedelta(
                    days=MAX_EXPIRY_DAYS):
            refuse("row_expiry_beyond_ninety_days",
                   label + " expiry sits beyond the adopted "
                   "ninety-day bound")

    expected = record["expected_flags"]
    if not isinstance(expected, list) or not expected \
            or not all(isinstance(name, str) and _visible(name)
                       for name in expected) \
            or len(set(expected)) != len(expected):
        refuse("expected_flags_invalid",
               "expected flag set must be named before the run, "
               "every name a plain string")
        expected = []
    elif tuple(expected) != CANONICAL_EXPECTED_FLAGS:
        refuse("expected_flags_not_canonical",
               "expected flags must be the canonical set named "
               "by the caller contract, in order")
    currency = record["flag_currency"]
    if not isinstance(currency, dict) \
            or set(currency) != CURRENCY_FIELDS:
        refuse("flag_currency_fields_mismatch",
               "flag currency must carry read head and flags")
    else:
        if currency["read_at_head"] != settled_head:
            refuse("flag_currency_stale_head",
                   "flag currency must be read at the settled head, "
                   "never at an older head")
        flags = currency["flags"]
        if not isinstance(flags, dict) \
                or set(flags) != set(expected) \
                or not all(isinstance(value, bool)
                           for value in flags.values()):
            refuse("flag_currency_set_mismatch",
                   "flags read must equal the expected set named "
                   "before the run, values boolean")

    modes = record["modes"]
    if not isinstance(modes, dict) or set(modes) != set(MODE_NAMES):
        refuse("modes_mismatch",
               "both flag modes must be recorded, flag_on and "
               "flag_off")
        modes = {}
    clean_modes = {}
    for name in MODE_NAMES:
        mode = modes.get(name)
        if not isinstance(mode, dict) or set(mode) != MODE_FIELDS:
            refuse("mode_fields_mismatch", name)
            continue
        clean_modes[name] = mode
        if mode["head"] != settled_head:
            refuse("mode_head_mismatch",
                   name + " must run on the settled head; one mode "
                   "on another head is not both modes")
        for field in ("ran", "skipped", "real_exit", "wrapper_exit"):
            if not _exact_int(mode[field]) or mode[field] < 0:
                refuse("mode_count_not_exact_int",
                       name + " " + field + " must be an exact "
                       "integer, boolean never counts")
        if _exact_int(mode["ran"]) and _exact_int(mode["skipped"]) \
                and mode["skipped"] > mode["ran"]:
            refuse("mode_skipped_exceeds_ran", name)
        if _exact_int(mode["ran"]) and mode["ran"] == 0:
            refuse("mode_ran_zero",
                   name + " ran zero tests; an empty mode is "
                   "never a clean mode")
        elif _exact_int(mode["ran"]) and _exact_int(mode["skipped"]) \
                and mode["skipped"] == mode["ran"]:
            refuse("mode_all_skipped",
                   name + " skipped every test it ran")
        if not isinstance(mode["strips"], list) \
                or not all(isinstance(item, str)
                           for item in mode["strips"]) \
                or mode["strips"] != list(expected):
            refuse("mode_strips_mismatch",
                   name + " boundary strips must equal the "
                   "expected flag set named before the run")
        if mode["wrapper_exit"] == 0 and mode["real_exit"] != 0:
            refuse("wrapper_masks_real_exit",
                   name + " wrapper zero beside a real nonzero "
                   "exit is red")
        elif mode["real_exit"] != 0 or mode["wrapper_exit"] != 0:
            refuse("mode_not_pass", name + " exits must both be zero")
    if len(clean_modes) == 2:
        on, off = clean_modes["flag_on"], clean_modes["flag_off"]
        if (on["ran"], on["skipped"]) != (off["ran"], off["skipped"]):
            refuse("mode_counts_differ",
                   "both modes are the same canonical suite; ran "
                   "and skipped counts must match exactly")
        if on["strips"] != off["strips"]:
            refuse("mode_strips_differ",
                   "boundary strips must match between modes or "
                   "the difference must be named with its reason")

    return {"ok": not findings, "findings": findings,
            "counts": counts, "grants": dict(GRANTS)}
