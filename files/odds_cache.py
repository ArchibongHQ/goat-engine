#!/usr/bin/env python3
"""Odds cache freshness, one definition.

A cached odds body is fresh only inside the age limit. The
limit matches the Arbiter odds preflight threshold of 4
hours: a body older than that is stale, is named, and is
refetched live instead of reused. On 2 Jan 2027 a fresh
generation reused same day cached bodies past the threshold,
the preflight refused them, and reacquisition cost about 90
minutes. The raw cache file mtime is the true fetch time: a
live fetch writes the file and a cache hit leaves it alone.
"""
import os
import time

ODDS_CACHE_MAX_AGE_S = 4 * 3600


def cached_body_age_s(path, now=None):
    """Age in seconds of a cached body, or None when absent."""
    try:
        modified = os.path.getmtime(path)
    except OSError:
        return None
    return (time.time() if now is None else now) - modified


def cached_body_fresh(path, max_age_s=ODDS_CACHE_MAX_AGE_S,
                      now=None):
    """True when a cached body exists inside the age limit.

    Inputs: cache file path, age limit in seconds, optional
    epoch seconds for now. Output: bool. An absent file, an
    unreadable mtime or an age past the limit is not fresh,
    so the caller refetches live and names the stale body.
    """
    age = cached_body_age_s(path, now=now)
    return age is not None and age <= max_age_s
