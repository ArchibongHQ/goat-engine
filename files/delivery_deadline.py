"""Bounded deadlines for delivery steps, with a named timeout.

Purpose: on 2 Jan 2027 the Telegram withheld send, the WhatsApp
job creation and a checklist restart each hung with an empty log,
so nobody could tell a slow step from a dead one and no ledger
record named the outcome. Every delivery step now runs under one
deadline. When it fires, ``DeliveryTimeout`` names the step and
the budget, and the caller records that outcome (for a send, an
ambiguous ledger entry that blocks any duplicate retry) instead
of hanging until an outside caller kills the process.

Inputs: a budget in seconds and a step name. Failure behaviour:
a non-positive or non-finite budget refuses by name before any
work starts. The deadline uses SIGALRM, so it only arms on the
main thread of a Unix process; off the main thread it is a no-op
and the step keeps its own inner timeouts (curl caps, subprocess
timeouts), never a silent unbounded wait added here.

Nested deadlines share one stack and one timer armed at the
earliest expiry on the stack. An inner deadline can never
replace or extend an outer one: when the inner block ends, the
timer is rearmed for whatever time the outer deadline actually
has left, and when the outer deadline is the earliest expiry
the timeout names the outer step even inside the inner block.
A timer that was already armed before the outermost deadline
is restored with its remaining time reduced by the time spent
inside, never handed back in full.

A block that finishes after its budget still raises, even when
the signal handler never ran inside it, for example because
SIGALRM was blocked or the process was not scheduled until the
work had already returned. Late completion is a timeout, never
a silent success. The clock reads CLOCK_MONOTONIC directly:
other code in this codebase replaces ``time.sleep`` and patches
``time.monotonic`` on the shared stdlib module, and a delivery
deadline must not inherit a frozen or virtual clock from that,
whenever this module happens to be first imported.
"""
import math
import signal
import threading
import time
from contextlib import contextmanager

# For the reason in the module docstring: reading
# time.monotonic would let a patched stdlib clock freeze every
# expiry and rearm the timer for ever, and capturing it at
# import would still inherit the patch when this module is
# first imported after the patch leaked. clock_gettime is the
# same underlying monotonic clock, read directly.
if hasattr(time, "clock_gettime") and hasattr(
        time, "CLOCK_MONOTONIC"):
    def _monotonic():
        return time.clock_gettime(time.CLOCK_MONOTONIC)
else:  # pragma: no cover - non-Unix fallback
    _monotonic = time.monotonic


class DeliveryTimeout(TimeoutError):
    """Named deadline expiry for one delivery step."""


# Frames for the deadlines active on the main thread, outermost
# first. Each frame is a dict with the step name, its budget,
# its monotonic expiry, and whether it has already fired. The
# outermost frame also carries the handler and timer that were
# in place before it, so they can be restored on exit.
_STACK = []


def _arm_timer():
    """Arm SIGALRM at the earliest live expiry, or disarm.

    The earliest expiry wins across every nested frame and any
    timer that predated the outermost frame. A frame that has
    already fired is excluded, so unwinding from its timeout
    never rearms it and fires it a second time.
    """
    expiries = [frame["expiry"] for frame in _STACK
                if not frame["fired"]]
    if _STACK and _STACK[0]["external_expiry"] is not None \
            and not _STACK[0]["external_fired"]:
        expiries.append(_STACK[0]["external_expiry"])
    if not expiries:
        signal.setitimer(signal.ITIMER_REAL, 0)
        return
    remaining = min(expiries) - _monotonic()
    # An expiry already due fires at once rather than being
    # dropped, for example when an inner block ends just after
    # the outer deadline passed.
    signal.setitimer(signal.ITIMER_REAL, max(remaining, 0.001))


def _fire(signum, frame):
    """Raise for the earliest expiry that is now due."""
    now = _monotonic()
    due = [entry for entry in _STACK
           if not entry["fired"] and entry["expiry"] <= now + 0.002]
    if due:
        entry = min(due, key=lambda item: item["expiry"])
        entry["fired"] = True
        raise DeliveryTimeout(
            "delivery_timeout: %s exceeded its %.3gs deadline; "
            "the outcome is ambiguous and must be recorded, "
            "never blindly retried"
            % (entry["step"], entry["budget"]))
    if _STACK and _STACK[0]["external_expiry"] is not None \
            and _STACK[0]["external_expiry"] <= now + 0.002:
        # The timer that predated our deadlines is due. Hand it
        # to its own handler instead of naming one of our steps.
        outer = _STACK[0]
        if outer["previous_interval"] > 0:
            while outer["external_expiry"] <= now:
                outer["external_expiry"] += \
                    outer["previous_interval"]
        else:
            outer["external_fired"] = True
        handler = outer["previous_handler"]
        if callable(handler):
            handler(signum, frame)
            _arm_timer()
            return
        if handler == signal.SIG_DFL:
            # The earlier timer would have ended the process.
            # Restore its disposition and deliver it rather
            # than silently swallowing it inside our deadline.
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, handler)
            signal.raise_signal(signal.SIGALRM)
        _arm_timer()
        return
    # A spurious or early signal: rearm for the real expiry.
    _arm_timer()


@contextmanager
def deadline(seconds, step):
    """Raise DeliveryTimeout if the block outlives ``seconds``.

    ``step`` is the plain name recorded in the error, for example
    ``telegram_send`` or ``whatsapp_jobs``. Nested deadlines
    never extend an outer deadline, and the previous SIGALRM
    handler and timer are restored on exit with the time spent
    inside deducted, so no deadline leaks into the next step.
    """
    if isinstance(seconds, bool):
        raise DeliveryTimeout(
            "delivery_timeout_invalid: %s budget %r is not a "
            "number of seconds" % (step, seconds))
    try:
        budget = float(seconds)
    except (TypeError, ValueError):
        raise DeliveryTimeout(
            "delivery_timeout_invalid: %s budget %r is not a "
            "number of seconds" % (step, seconds)) from None
    if not math.isfinite(budget) or budget <= 0:
        raise DeliveryTimeout(
            "delivery_timeout_invalid: %s budget %r must be a "
            "positive number of seconds" % (step, seconds))
    if threading.current_thread() is not threading.main_thread() \
            or not hasattr(signal, "setitimer"):
        yield
        return

    now = _monotonic()
    entry = {
        "step": step,
        "budget": budget,
        "expiry": now + budget,
        "fired": False,
        "external_expiry": None,
        "external_fired": False,
        "previous_handler": None,
        "previous_interval": 0.0,
    }
    outermost = not _STACK
    if outermost:
        previous_timer = signal.getitimer(signal.ITIMER_REAL)
        entry["previous_handler"] = signal.getsignal(
            signal.SIGALRM)
        if previous_timer[0] > 0:
            entry["external_expiry"] = now + previous_timer[0]
            entry["previous_interval"] = previous_timer[1]

    def cleanup():
        # Safe to run twice: a signal landing inside cleanup
        # itself re-enters through an except path below, and
        # the second pass must finish the restore. Removing
        # the entry, then rearming from the live stack or
        # restoring from the recorded external expiry, are
        # both repeatable without changing the outcome.
        for index, active in enumerate(_STACK):
            if active is entry:
                del _STACK[index]
                break
        if _STACK:
            # An outer deadline is still live, including when
            # the caller catches an inner timeout and keeps
            # working. Rearm for its true remaining time.
            _arm_timer()
        elif outermost:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM,
                          entry["previous_handler"])
            if entry["external_expiry"] is not None \
                    and not entry["external_fired"]:
                remaining = entry["external_expiry"] \
                    - _monotonic()
                # Restore the earlier timer with the time spent
                # inside deducted. If it came due while our
                # deadline ran, arm it to fire at once under
                # its own handler rather than dropping it.
                signal.setitimer(
                    signal.ITIMER_REAL,
                    max(remaining, 0.001),
                    entry["previous_interval"])

    _STACK.append(entry)
    try:
        if outermost:
            signal.signal(signal.SIGALRM, _fire)
        _arm_timer()
        yield
    except BaseException:
        # Includes the handler raising at the yield point and
        # a signal landing during entry setup, before the
        # block ever ran: the entry must not leak onto the
        # stack and poison the next deadline.
        cleanup()
        raise
    # Normal completion. The block may still have outlived its
    # budget, or an outer budget, without the handler running:
    # SIGALRM blocked, or the process unscheduled until the
    # work returned. That is a timeout by the contract above,
    # so name the earliest due frame instead of succeeding.
    due = None
    try:
        now = _monotonic()
        due_frames = [frame for frame in _STACK
                      if not frame["fired"]
                      and frame["expiry"] <= now]
        if due_frames:
            due = min(due_frames,
                      key=lambda frame: frame["expiry"])
            due["fired"] = True
        cleanup()
    except BaseException:
        cleanup()
        raise
    if due is not None:
        raise DeliveryTimeout(
            "delivery_timeout: %s exceeded its %.3gs deadline; "
            "the outcome is ambiguous and must be recorded, "
            "never blindly retried"
            % (due["step"], due["budget"]))
