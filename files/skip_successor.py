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

Rules carried from lanes 905 and 969:
- UNKNOWN is never truth. A row whose result reads unknown is
  unjudged, never skipped and never passed. A row with UNKNOWN
  owner or expiry refuses by name; the tool invents no names.
- Owner, producer, and evaluator stay separate, in the header and
  on every row. Self-evaluation refuses.
- Flag currency is read at the settled head or it refuses. The flag
  set read must equal the expected set named before the run; a
  missing flag or a ninth flag appearing after the fact refuses.
- Both flag modes run on the one settled head, with matching ran
  and skipped counts, matching boundary strips, and real and
  wrapper exits recorded separately. Wrapper zero beside a real
  nonzero exit refuses.
- Grants are fixed false. This checker can refuse; it can never
  grant a board, a booking, a delivery, or a halt lift.

The pure core opens no file and reads no clock, environment,
network, or subprocess. rows_from_register parses register text
handed to it; it does not read the register itself.
"""

import re
from datetime import date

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


def _visible(value):
    return isinstance(value, str) and bool(value.strip()) \
        and value.strip().upper() != "UNKNOWN"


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
        if not line.startswith("|") or "UNKNOWN" not in line \
                and "files/" not in line and "app/" not in line:
            continue
        cells = [cell.strip() for cell in line.strip().strip("|")
                 .split("|")]
        if len(cells) != 5 or cells[0] in ("Skip site", "---") \
                or set(cells[0]) <= {"-", " "}:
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
    if record["owner"] == record["evaluator"]:
        refuse("owner_is_evaluator",
               "nightly owner must not evaluate its own run")
    if record["producer"] == record["evaluator"]:
        refuse("producer_is_evaluator",
               "register producer must not evaluate its own register")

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
        if row["check_id"] in seen:
            refuse("row_duplicate", str(row["check_id"]))
        seen.add(row["check_id"])
        if row["result"] not in RESULT_WORDS:
            refuse("row_result_unknown_word", str(row["check_id"]))
        else:
            counts[row["result"]] += 1
            if row["result"] == "unknown":
                refuse("unknown_unjudged",
                       str(row["check_id"]) + " is unjudged, "
                       "never skipped and never passed")
        if not _visible(row["owner"]) or not _visible(row["expiry"]):
            refuse("unknown_owner_or_expiry",
                   str(row["check_id"]) + " owner and expiry must "
                   "be named by a person, never invented")
        if row["owner"] == row["evaluator"]:
            refuse("row_owner_is_evaluator", str(row["check_id"]))
        expiry = _parse_date(row["expiry"])
        if _visible(row["expiry"]) and expiry is None:
            refuse("row_expiry_invalid", str(row["check_id"]))
        elif expiry is not None and board_date is not None \
                and expiry < board_date:
            refuse("row_expired",
                   str(row["check_id"]) + " expired before the "
                   "board date; expiry never rolls forward")

    expected = record["expected_flags"]
    if not isinstance(expected, list) or not expected \
            or len(set(expected)) != len(expected) \
            or not all(_visible(name) for name in expected):
        refuse("expected_flags_invalid",
               "expected flag set must be named before the run")
        expected = []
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
