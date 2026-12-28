"""sentry_pipeline.py: redacted error capture for the Python board pipeline.

Purpose: when a pipeline run breaks, send one redacted error report to
Sentry through the same hand written envelope route the app uses, so
the failure is visible outside local logs. No new dependency.

Inputs: an exception or message, optional small context, and a DSN
supplied by the caller from its deploy environment. This module never
reads a credential file and never prints the DSN.

Outputs: a plain result dict. Captured true only when Sentry accepted
the event. Every weaker shape returns captured false with a named
reason, so a caller can never misread silence as success.

Failure behaviour: capture never raises into the pipeline. Error
reporting must not break the board run it reports on. Unconfigured or
malformed configuration refuses before any network call.
"""

import json
import os
import re
import traceback
import urllib.request
import uuid
from datetime import datetime, timezone
from urllib.parse import urlparse

# Caps keep one event small enough to accept and cheap enough to send
# during an error storm. Truncation is named, never silent.
MESSAGE_CAP = 1000
FRAME_CAP = 20
CONTEXT_CAP = 20
DEFAULT_MAX_EVENTS = 20
DEFAULT_TIMEOUT_SECONDS = 5

# Same ingest host rule as the app configuration slice: plain or
# regional Sentry ingest hosts only, so a wrong or lookalike host in
# the environment never receives error context.
_INGEST_HOST = re.compile(
    r"^o\d+\.ingest(\.[a-z]{2})?\.sentry\.io$")

_REDACTIONS = [
    # Email addresses.
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[redacted]"),
    # Query strings on any web address.
    (re.compile(r"(https?://[^\s?]+)\?[^\s]*"), r"\1?[redacted]"),
    # Bearer values and key shaped values.
    (re.compile(r"\bBearer\s+[A-Za-z0-9._~+/-]+=*"), "[redacted]"),
    (re.compile(r"\bAIza[A-Za-z0-9_-]{10,}"), "[redacted]"),
    (re.compile(r"\b(sk|pk|rk)-[A-Za-z0-9_-]{10,}"), "[redacted]"),
    # Home directory paths name the operator account layout.
    (re.compile(r"/home/[^/\s]+"), "[home]"),
    (re.compile(r"/root(?=/|\s|$)"), "[home]"),
]

_SECRET_KEY = re.compile(
    r"password|secret|token|key|auth|cookie|dsn|card|email|phone",
    re.IGNORECASE)


def redact_message(text):
    """Return text safe to send: secrets stripped, length capped.

    Input is any value; output is a string of at most the message cap
    plus a named truncation marker when the cap cut it.
    """
    cleaned = str(text or "")
    for pattern, replacement in _REDACTIONS:
        cleaned = pattern.sub(replacement, cleaned)
    if len(cleaned) > MESSAGE_CAP:
        cleaned = cleaned[:MESSAGE_CAP] + " [truncated]"
    return cleaned


def _clean_context(context):
    """Keep at most the context cap of small named facts.

    Secret shaped keys are replaced with a redacted marker. Values
    pass through the same redaction as the message.
    """
    if not isinstance(context, dict):
        return {}
    cleaned = {}
    for key in list(context)[:CONTEXT_CAP]:
        name = str(key)[:80]
        if _SECRET_KEY.search(name):
            cleaned[name] = "[redacted]"
        else:
            cleaned[name] = redact_message(context[key])[:500]
    return cleaned


def _parse_dsn(dsn):
    """Validate a DSN and return its parts, or None when malformed.

    A valid DSN is https, carries a public key as the username, no
    password, no port, an ingest host, and a numeric project path.
    """
    try:
        parts = urlparse(str(dsn or ""))
        port = parts.port
    except ValueError:
        return None
    if parts.scheme != "https" or not parts.username or parts.password:
        return None
    if port or parts.query or parts.fragment:
        return None
    if not _INGEST_HOST.match(parts.hostname or ""):
        return None
    project = parts.path.strip("/")
    if not project.isdigit():
        return None
    return {"host": parts.hostname, "public_key": parts.username,
            "project": project}


def _default_transport(url, body, headers, timeout):
    """POST the envelope with the standard library only.

    Returns the status code and reply text. Network errors raise to
    the caller, which names them instead of propagating.
    """
    request = urllib.request.Request(url, data=body, headers=headers,
                                     method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            return reply.status, reply.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode("utf-8", "replace")


class PipelineErrorCapture:
    """One capture owner for a pipeline process.

    The storm cap counts sent events for the life of the process, so
    a repeating failure cannot spend the whole project quota.
    """

    def __init__(self, dsn=None, environment=None, transport=None,
                 max_events=DEFAULT_MAX_EVENTS,
                 timeout=DEFAULT_TIMEOUT_SECONDS):
        # The DSN comes from the caller or the deploy environment by
        # name. It is stored for the request header only and never
        # returned, logged, or placed in an event.
        self._dsn = _parse_dsn(
            dsn if dsn is not None else os.environ.get("SENTRY_DSN", ""))
        self._dsn_given = bool(
            dsn if dsn is not None else os.environ.get("SENTRY_DSN"))
        self._environment = environment or os.environ.get(
            "GOAT_ENV", "local")
        self._transport = transport or _default_transport
        self._max_events = max_events
        self._timeout = timeout
        self._sent = 0

    def capture(self, error, context=None):
        """Capture one exception or message. Never raises.

        Returns captured true with the event id Sentry returned, or
        captured false with a named reason and zero network where the
        reason is configuration or the storm cap.
        """
        if not self._dsn_given:
            return {"captured": False, "reason": "vendor_not_configured"}
        if self._dsn is None:
            return {"captured": False, "reason": "dsn_malformed"}
        if self._sent >= self._max_events:
            return {"captured": False, "reason": "rate_limited"}
        try:
            body, event_id = self._envelope(error, context)
            url = "https://{host}/api/{project}/envelope/".format(
                **self._dsn)
            headers = {
                "content-type": "application/x-sentry-envelope",
                "x-sentry-auth": (
                    "Sentry sentry_version=7, sentry_client="
                    "goat-pipeline/1.0, sentry_key="
                    + self._dsn["public_key"]),
            }
            status, reply = self._transport(url, body, headers,
                                            self._timeout)
        except Exception:
            return {"captured": False, "reason": "vendor_unavailable"}
        if status != 200:
            return {"captured": False,
                    "reason": "vendor_http_{}".format(status)}
        self._sent += 1
        returned = event_id
        try:
            returned = json.loads(reply).get("id") or event_id
        except (ValueError, AttributeError):
            pass
        return {"captured": True, "event_id": returned}

    def _envelope(self, error, context):
        """Build the envelope bytes and its event id.

        Frames carry file basename, line and function only. Local
        variables, arguments and full paths never leave the process.
        """
        event_id = uuid.uuid4().hex
        now = datetime.now(timezone.utc).isoformat()
        if isinstance(error, BaseException):
            error_type = type(error).__name__
            message = redact_message(error)
            frames = [{
                "filename": os.path.basename(frame.filename),
                "lineno": frame.lineno,
                "function": frame.name,
            } for frame in traceback.extract_tb(
                error.__traceback__)[-FRAME_CAP:]]
        else:
            error_type = "PipelineMessage"
            message = redact_message(error)
            frames = []
        event = {
            "event_id": event_id,
            "timestamp": now,
            "level": "error",
            "platform": "python",
            "environment": self._environment,
            # No version value exists in the pipeline today. The named
            # absent marker keeps that honest instead of inventing one.
            "release": "release_absent",
            "message": {"formatted": message},
            "exception": {"values": [{
                "type": error_type,
                "value": message,
                "stacktrace": {"frames": frames},
            }]},
            "extra": _clean_context(context),
        }
        header = {"event_id": event_id, "sent_at": now}
        item = {"type": "event", "content_type": "application/json"}
        lines = [json.dumps(header), json.dumps(item), json.dumps(event)]
        return ("\n".join(lines) + "\n").encode("utf-8"), event_id
