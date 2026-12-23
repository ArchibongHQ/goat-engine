"""State scope separation (Item 8).

Four scopes, enforced in code. Run scope dies with the run.
Board scope holds one day's signed manifest and its receipts.
Season scope holds calibration, settlement, and closing line
records. Lane scope holds working notes that no other lane
reads as truth. Side files are evidence, never inputs, unless
a promotion step moves them into the canonical board files.
Credentials never belong in scoped state.
"""
from __future__ import annotations

SCOPES = ("run", "board", "season", "lane")
_CREDENTIAL_KEYS = ("password", "secret", "token", "api_key",
                    "apikey", "credential", "private_key")
_EVIDENCE_MARKERS = ("side", "evidence", "sidecar", "scratch")
_SEASON_MARKERS = ("calibration", "settlement", "closing_line",
                   "clv_", "season")
_LANE_MARKERS = ("lane_notes", "working_notes", "handoff")
_RUN_MARKERS = ("staging", ".tmp", "run_tmp", "tmp_")


class ScopeError(ValueError):
    """A document was used outside its declared scope."""


def _check_no_credentials(obj, path=""):
    if isinstance(obj, dict):
        for key, value in obj.items():
            lowered = str(key).lower()
            if any(marker in lowered
                   for marker in _CREDENTIAL_KEYS):
                raise ScopeError(
                    "credential key %r at %s must never sit in "
                    "scoped state" % (key, path or "root"))
            _check_no_credentials(value, path + "/" + str(key))
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            _check_no_credentials(value, "%s/%d" % (path, index))


def tag_document(doc, scope, board_date=None, canonical=False,
                 evidence=False):
    """Return a copy carrying its scope header."""
    if scope not in SCOPES:
        raise ScopeError("unknown scope %r, expected one of %s"
                         % (scope, ", ".join(SCOPES)))
    _check_no_credentials(doc)
    tagged = dict(doc)
    tagged["_scope"] = {
        "scope": scope,
        "board_date": board_date,
        "canonical": bool(canonical),
        "evidence_only": bool(evidence),
    }
    return tagged


def scope_of(doc):
    header = (doc or {}).get("_scope") or {}
    return header.get("scope")


def validate_scope(doc, expected):
    actual = scope_of(doc)
    if actual != expected:
        raise ScopeError(
            "document scope is %r, this step requires %r scope"
            % (actual, expected))
    _check_no_credentials(doc)
    return doc


def classify_name(name):
    """Scope implied by a file name. Evidence wins over board,
    so a side file can never pass as a canonical input by
    carrying a board sounding name."""
    lowered = str(name).lower()
    if any(marker in lowered for marker in _EVIDENCE_MARKERS):
        return "evidence"
    if any(marker in lowered for marker in _SEASON_MARKERS):
        return "season"
    if any(marker in lowered for marker in _LANE_MARKERS):
        return "lane"
    if any(marker in lowered for marker in _RUN_MARKERS):
        return "run"
    return "board"


def assert_booking_input(doc, name=None):
    """Booking and delivery read canonical board scope only."""
    if name is not None and classify_name(name) == "evidence":
        raise ScopeError(
            "%s is a side file. Side files are evidence only "
            "and are never booking or delivery inputs." % name)
    header = (doc or {}).get("_scope") or {}
    if header.get("evidence_only"):
        raise ScopeError(
            "evidence only document refused as booking input")
    if header.get("scope") != "board" \
            or not header.get("canonical"):
        raise ScopeError(
            "booking input must be canonical board scope, got "
            "scope %r canonical %r"
            % (header.get("scope"), header.get("canonical")))
    return doc


def _pick_signature(board):
    rows = (board or {}).get("rows") or []
    return sorted(
        (str(row.get("eventId") or row.get("event_id")),
         str(row.get("market")), str(row.get("outcome")))
        for row in rows if isinstance(row, dict))


def resolve_delivery(canonical, side):
    """Deliver from canonical. A disagreeing side file is
    flagged as evidence, never promoted by disagreement."""
    flags = []
    if side is not None \
            and _pick_signature(side) != _pick_signature(canonical):
        flags.append(
            "side file disagrees with the canonical board; "
            "delivered from canonical, side file kept as "
            "evidence only")
    return canonical, flags


def label_can_attach(label, leg, board_date):
    """A gate label attaches only to the exact leg, on the
    exact board date, it was stamped for. A stale label from
    a previous day or a different leg cannot attach."""
    if not isinstance(label, dict) or not isinstance(leg, dict):
        return False
    return (
        str(label.get("board_date")) == str(board_date)
        and str(label.get("event_id"))
        == str(leg.get("event_id") or leg.get("eventId"))
        and str(label.get("market")) == str(leg.get("market"))
        and str(label.get("outcome")) == str(leg.get("outcome")))
