"""Named plumbing shim for the absent Oracle atomic_io import.

Deviation table entry, 24 December 2026: imported Oracle files
tools/scrape_google_ai.py, tools/fetch_injuries_aimode.py and
tools/scrape_fixtures.py import atomic_replace_with_retry from a
top level atomic_io module that was never imported into
files/oracle_imported. This shim lives outside the frozen tree and
supplies only that one file replacement function so verbatim Oracle
code can import. It carries no Oracle behaviour, no selection logic
and no data logic. The permanent fix is a verbatim import of the
real atomic_io from Oracle under a new manifest entry, at which
point this shim must be removed from the import path.
"""
import os
import time


def atomic_replace_with_retry(src, dst, retries=50, delay_s=0.1):
    """Replace dst with src, retrying transient Windows lock errors.

    The imported call sites name this function as the WinError 32
    lock resilient os.replace. On other platforms os.replace is
    already atomic, and a permission error is retried briefly in
    case a reader holds the destination open.
    """
    last = None
    for _ in range(max(1, int(retries))):
        try:
            os.replace(src, dst)
            return dst
        except PermissionError as err:  # WinError 32 sharing violation
            last = err
            time.sleep(delay_s)
    raise last
