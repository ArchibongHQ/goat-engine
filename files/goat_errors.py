"""goat_errors.py — typed error taxonomy for G.O.A.T. (ORACLE import item 2).

Every error the pipeline raises must carry one of the top-level codes in
ERROR_CODES. The taxonomy is deliberately CAPPED at 6-10 top-level classes:
sprawling taxonomies rot (ORACLE review warning). Detail lives in the
``subtype`` field, never in a new top-level class.

Each code carries:
  retryable:   "yes" (safe to retry automatically), "no" (do not retry),
               "ask-human" (stop and ask Peter / the coordinator).
  default_action: what the pipeline does when the error is raised and no
               caller overrides it.

Retryable values are the only three allowed; anything else is a bug and
AgentError raises ValueError at construction time.

Usage:
    from goat_errors import AgentError, make_error, ERROR_CODES

    err = make_error("SOURCE_UNAVAILABLE", "sportybet_api",
                     "SportyBet E2 sweep returned HTTP 500",
                     context={"endpoint": "E2", "status": 500})
    err.to_dict()   # JSON-serialisable, goes into manifest["errors"]

    raise CostCapExceeded(...)   # see run_manifest.py; it carries an
                                 # AgentError with code CONFIG_ERROR.
"""

from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone

# ---------------------------------------------------------------------------
# The taxonomy. EIGHT top-level classes (cap: 10). Do not add a ninth
# without retiring one and recording the change in the plan.
# ---------------------------------------------------------------------------
ERROR_CODES = {
    "SOURCE_UNAVAILABLE": {
        "retryable": "yes",
        "default_action": "retry with backoff (max 3 attempts), then record "
                          "the source as down and continue without it; "
                          "never invent the missing data.",
        "description": "A data or odds source could not be reached or "
                       "returned an error (HTTP error, timeout, empty "
                       "response, bot-wall).",
    },
    "DATA_STALE": {
        "retryable": "yes",
        "default_action": "re-fetch once; if still stale, flag the affected "
                          "fixtures thin-data and continue — a stale value "
                          "is never silently treated as fresh.",
        "description": "A source answered but its data is older than the "
                       "staleness threshold (3 days for league tables / "
                       "form; see plan §6) or carries a stale timestamp.",
    },
    "IDENTITY_AMBIGUOUS": {
        "retryable": "ask-human",
        "default_action": "stop the affected fixture from analysis; record "
                          "it as a no-bet with reason code "
                          "identity_ambiguous; never guess which team or "
                          "league a record belongs to.",
        "description": "A fixture cannot be keyed unambiguously by its "
                       "sr:match eventId, or a Senior/Junior pair cannot be "
                       "told apart (same club, same day, no level label).",
    },
    "VALIDATION_FAILED": {
        "retryable": "no",
        "default_action": "stop the run before booking (validate_board.py "
                          "exit 1); the board must be corrected and "
                          "re-validated, never booked around the failure.",
        "description": "A machine-asserted rule failed (validate_board.py "
                       "FAIL, checklist blocking FAIL, combined-score "
                       "mismatch, no-Under violation, DNB/DC arithmetic).",
    },
    "BOOKING_AMBIGUOUS": {
        "retryable": "ask-human",
        "default_action": "do NOT retry the E3 call blindly and do NOT "
                          "re-book the slip; record the slip as unbooked "
                          "with the ambiguous state, and ask the coordinator "
                          "whether a code was in fact created.",
        "description": "A booking call returned an ambiguous outcome "
                       "(timeout after send, code returned but legs "
                       "unconfirmed, total mismatch) — re-booking could "
                       "create a duplicate slip.",
    },
    "DELIVERY_FAILED": {
        "retryable": "yes",
        "default_action": "retry the send once; if it still fails, record "
                          "the delivery as WITHHELD (never as delivered) "
                          "and surface it to the coordinator.",
        "description": "The report or codes could not be delivered (chat / "
                       "Telegram send failed, 2xx without an ok body, "
                       "document rejected). A failed delivery is never "
                       "logged as DELIVERED.",
    },
    "CONFIG_ERROR": {
        "retryable": "no",
        "default_action": "stop the run; fix the configuration (cap, key, "
                          "threshold, category list) and re-run. Includes "
                          "the OddsPapi 250/month cap being exceeded.",
        "description": "Configuration is wrong or a hard limit would be "
                       "breached: OddsPapi monthly cap, unknown slip "
                       "category, bad threshold, missing required setting.",
    },
    "INTERNAL_ERROR": {
        "retryable": "ask-human",
        "default_action": "stop the run; record the traceback in the "
                          "manifest error context (never in the delivered "
                          "report) and hand to the coordinator.",
        "description": "An unexpected internal failure: crash, corrupt "
                       "input file, wrong-shaped board, unhandled "
                       "exception. The catch-all — if it fires often, the "
                       "taxonomy or the code is wrong, not the data.",
    },
}

MAX_TOP_LEVEL_CODES = 10
RETRYABLE_VALUES = ("yes", "no", "ask-human")

# Fail closed at import time: the cap is part of the contract.
assert len(ERROR_CODES) <= MAX_TOP_LEVEL_CODES, (
    f"error taxonomy has {len(ERROR_CODES)} top-level codes, cap is "
    f"{MAX_TOP_LEVEL_CODES} — retire one before adding another"
)


@dataclass
class AgentError:
    """One typed pipeline error. JSON-serialisable via to_dict()."""

    code: str
    subtype: str
    message: str
    retryable: str = field(default=None)
    context: dict = field(default_factory=dict)
    timestamp: str = field(default=None)

    def __post_init__(self):
        if self.code not in ERROR_CODES:
            raise ValueError(
                f"unknown error code {self.code!r}; must be one of "
                f"{sorted(ERROR_CODES)}"
            )
        if not self.subtype or not isinstance(self.subtype, str):
            raise ValueError("AgentError requires a non-empty subtype string")
        if not self.message or not isinstance(self.message, str):
            raise ValueError("AgentError requires a non-empty message string")
        if self.retryable is None:
            self.retryable = ERROR_CODES[self.code]["retryable"]
        if self.retryable not in RETRYABLE_VALUES:
            raise ValueError(
                f"retryable must be one of {RETRYABLE_VALUES}, got "
                f"{self.retryable!r}"
            )
        if not isinstance(self.context, dict):
            raise ValueError("AgentError context must be a dict")
        if self.timestamp is None:
            self.timestamp = datetime.now(timezone.utc).isoformat()

    @property
    def default_action(self):
        return ERROR_CODES[self.code]["default_action"]

    def to_dict(self):
        return {
            "code": self.code,
            "subtype": self.subtype,
            "message": self.message,
            "retryable": self.retryable,
            "default_action": self.default_action,
            "context": self.context,
            "timestamp": self.timestamp,
        }

    @classmethod
    def from_dict(cls, d):
        return cls(
            code=d["code"],
            subtype=d["subtype"],
            message=d["message"],
            retryable=d.get("retryable"),
            context=d.get("context") or {},
            timestamp=d.get("timestamp"),
        )


def make_error(code, subtype, message, context=None, retryable=None):
    """Build an AgentError. retryable=None takes the code's default."""
    return AgentError(
        code=code,
        subtype=subtype,
        message=message,
        retryable=retryable,
        context=context or {},
    )


def code_info(code):
    """The taxonomy entry for a code (retryable / default_action /
    description). Raises KeyError on an unknown code."""
    return ERROR_CODES[code]
