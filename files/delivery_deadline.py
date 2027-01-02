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
"""
import math
import signal
import threading
from contextlib import contextmanager


class DeliveryTimeout(TimeoutError):
    """Named deadline expiry for one delivery step."""


@contextmanager
def deadline(seconds, step):
    """Raise DeliveryTimeout if the block outlives ``seconds``.

    ``step`` is the plain name recorded in the error, for example
    ``telegram_send`` or ``whatsapp_jobs``. The previous SIGALRM
    handler and timer are restored on exit, so nested or repeated
    deadlines never leak into the next step.
    """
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

    def _fire(signum, frame):
        raise DeliveryTimeout(
            "delivery_timeout: %s exceeded its %.3gs deadline; "
            "the outcome is ambiguous and must be recorded, "
            "never blindly retried" % (step, budget))

    previous_handler = signal.signal(signal.SIGALRM, _fire)
    previous_timer = signal.setitimer(signal.ITIMER_REAL, budget)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous_handler)
        if previous_timer[0] > 0:
            signal.setitimer(signal.ITIMER_REAL,
                             previous_timer[0], previous_timer[1])
