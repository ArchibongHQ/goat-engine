"""One calendar date out of every run label.

Fresh and revised boards live in folders like 2026-12-23-fresh.
On 23 Dec 2026 each entrypoint read that label its own way: the
report crashed parsing it as a date, the booker wrote a suffixed
booking file and journal, and the checklist looked for the all
fixtures file under the suffixed name. The label is not the date.
Every entrypoint derives the calendar date here, so a new suffix
cannot reopen the seam in one place while the others move on.
"""
import os
import re
from datetime import datetime

_DATE_PREFIX_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:[-_].*)?$")


def calendar_date(value):
    """YYYY-MM-DD from a label like 2026-12-23-fresh, else None.

    The date must be a real calendar date. A label that only looks
    like one, such as 2026-13-40-fresh, returns None so callers
    fail closed instead of naming files after a day that never was.
    """
    match = _DATE_PREFIX_RE.match(str(value or "").strip())
    if not match:
        return None
    try:
        datetime.strptime(match.group(1), "%Y-%m-%d")
    except ValueError:
        return None
    return match.group(1)


def run_label(run_dir):
    """Folder name as written, suffix and all."""
    return os.path.basename(os.path.normpath(str(run_dir or "")))


def run_date(run_dir):
    """Calendar date for a run folder.

    The folder itself first, then each parent: a fresh subfolder
    under the date folder and a suffixed date folder both resolve
    to the same day. A folder with no date in its path returns its
    own name, preserving the old behaviour for named test folders.
    """
    cur = os.path.normpath(str(run_dir or ""))
    for _ in range(6):
        found = calendar_date(os.path.basename(cur))
        if found:
            return found
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return run_label(run_dir)


def default_journal_path(run_dir):
    """Booking journal path for a run folder.

    New journals carry the plain calendar date. A journal written
    before this fix carries the suffixed label and may hold live
    codes, so when only the legacy name exists it stays the
    journal. Renaming past it would orphan those codes and the
    duplicate guard with them.
    """
    plain = os.path.join(
        run_dir, "booking_%s_journal.json" % run_date(run_dir))
    if os.path.exists(plain):
        return plain
    legacy = os.path.join(
        run_dir, "booking_%s_journal.json" % run_label(run_dir))
    if legacy != plain and os.path.exists(legacy):
        return legacy
    return plain


def discover_booking_file(run_dir):
    """Booking file the checklist should read for a run folder.

    The plain calendar date name first, then a legacy suffixed
    name written before this fix. When neither exists the plain
    path returns, so a pre-booking checklist names the exact file
    booking will write.
    """
    plain = os.path.join(run_dir, "booking_%s.json" % run_date(run_dir))
    if os.path.exists(plain):
        return plain
    legacy = os.path.join(run_dir, "booking_%s.json" % run_label(run_dir))
    if legacy != plain and os.path.exists(legacy):
        return legacy
    return plain
