#!/usr/bin/env python3
"""DNS diagnostic, adapter ready. It only reports whether a host
resolves through the system resolver. It never rewrites a host, never
pins an address, and never routes around a block: a failed lookup is
recorded so the caller can retry through its normal transport or
record the source as not publicly available. Kill switch:
GOAT_DNS_DIAGNOSTIC=0.
"""
import os
import socket


def diagnose(host, resolver=None, env=None):
    env = os.environ if env is None else env
    base = {"host": host, "rewrites_host": False, "pick_input": False}
    if str(env.get("GOAT_DNS_DIAGNOSTIC", "1")).strip() == "0":
        return dict(base, status="disabled")
    resolve = resolver or (lambda h: socket.gethostbyname_ex(h)[2])
    try:
        addresses = resolve(host)
    except Exception as exc:  # diagnostic only, never raises
        return dict(base, status="unresolved",
                    error="%s: %s" % (type(exc).__name__, exc))
    return dict(base, status="resolved" if addresses else "unresolved",
                address_count=len(addresses or []))
