#!/usr/bin/env python3
"""Remove stale snake_case alias entries from a booking journal (D-77).

One-off cleanup for the 9 Dec 2026 wrong-program run: the journal
holds 18 entries — 9 stale snake_case keys written by the legacy
booker at 07:26, 8 display-name keys written by the correct re-book
at 07:50-51, and the 02:03 "3 odds" entry. The canonical-key guard
fix stops new aliases forming; this script removes the existing ones.

Rules (conservative — never guess):
- The canonical key of a journal entry is its internal slip name,
  resolved through the slips config display map (display -> internal);
  an internal key stands as-is. Keys the config does not know are
  left alone.
- Within one canonical slip, the entry keyed by the DISPLAY name is
  kept; an alias entry is removed ONLY when its code equals the kept
  entry's code (the 9 Dec re-book was content-deterministic: same
  legs, same code). A code mismatch, or a group with no display-name
  entry, is left untouched and reported — a human decides.
- Backup first: the journal is copied to <journal>.pre-d77-prune.bak
  and the backup's sha256 is verified byte-identical before any write.
  An existing backup with different bytes refuses the run; an
  identical one is reused.

Usage:
    python3 prune_journal_aliases.py <journal-path>
        [--config <slips_config.json>] [--dry-run]

Exit 0: pruned (or nothing to prune). Exit 2: refused (ambiguous
group, unreadable config/journal, backup mismatch). Prints
before/after counts and every removed key. Never re-books anything
and never touches the booking file or codes.json. The pruned
journal is written through an exclusive temp inode in the journal
folder and moved onto its target with os.replace, so a name planted
at the old fixed temp path is never written through.
"""
import argparse
import hashlib
import json
import os
import shutil
import stat
import sys
import tempfile

sys.path.insert(0, os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/files"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import booking_journal  # noqa: E402
import slip_builder  # noqa: E402


# Display names retired by a rename. Corners 10 became Corners
# Rush 10 on 23 Dec 2026, so the current config display map no
# longer resolves the old journal key and the stale snake_case
# alias beside it would survive the prune.
HISTORICAL_DISPLAY_ALIASES = {
    "Corners 10": "corners_10",
    "Steady 2": "steady_2",
    # Retired 23 Dec 2026. Old journals keyed by these
    # display names must still group with their snake-case
    # alias, or the stale alias survives the prune.
    "Top 3 by Slip Score": "top_3_slip_score",
    "Top 3 by Slip Score (provisional)": "top_3_slip_score",
    "Short 5 by Slip Score": "top_5_slip_score",
    "Short 5 by Slip Score (provisional)": "top_5_slip_score",
    "Top 8 by Slip Score (step-up only)": "top_8_slip_score",
    "Top 8 by Slip Score (provisional, step-up only)":
        "top_8_slip_score",
    "Non-Under Three": "non_under_three",
    "Verified Three": "verified_three",
    "Plus-Line Away Five": "plus_line_away_five",
}


def _canonical_slip_key(key, internal_by_name):
    """One identity for a slip across its two name forms (D-77).

    Twin of book_slips_api.py's helper (ported here so this script
    stands alone): a display name resolves through internal_by_name,
    an internal name stands as-is. Split parts keep their suffix.
    """
    base, _, part = str(key or "").partition("_part")
    canon = ((internal_by_name or {}).get(base)
             or HISTORICAL_DISPLAY_ALIASES.get(base, base))
    return f"{canon}_part{part}" if part else canon


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_config(config_arg):
    path = config_arg
    if path is None:
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "slips_config.json")
        live = os.path.expanduser(
            "~/workspace/goals/daily-oracle-report-pipeline/files/slips_config.json")
        path = here if os.path.exists(here) else live
    return slip_builder.load_config(path), path


def plan_prune(journal, internal_by_name):
    """(to_remove, kept, ambiguous) for one journal's slips map.

    to_remove: alias keys safe to delete (same code as the kept
    display-name entry for the same canonical slip). kept: keys that
    stay. ambiguous: groups left untouched with the reason.
    Pure function: no I/O.
    """
    slips = journal.get("slips") or {}
    groups = {}
    for key in slips:
        groups.setdefault(
            _canonical_slip_key(key, internal_by_name), []).append(key)
    to_remove, kept, ambiguous = [], [], []
    for canon, keys in groups.items():
        display_keys = [k for k in keys
                        if k in internal_by_name
                        or k in HISTORICAL_DISPLAY_ALIASES]
        if len(display_keys) == 1 and len(keys) > 1:
            keep = display_keys[0]
            keep_code = (slips.get(keep) or {}).get("code")
            for key in keys:
                if key == keep:
                    kept.append(key)
                    continue
                code = (slips.get(key) or {}).get("code")
                if keep_code and code and code == keep_code:
                    to_remove.append(key)
                else:
                    ambiguous.append(
                        f"{canon}: alias {key!r} (code hash "
                        f"{hashlib.sha256(str(code or "").encode()).hexdigest()[:12]}) does not "
                        f"match kept {keep!r} (code hash "
                        f"{hashlib.sha256(str(keep_code or "").encode()).hexdigest()[:12]}) "
                        f"— left")
                    kept.append(key)
        elif len(display_keys) > 1:
            ambiguous.append(
                f"{canon}: {len(display_keys)} display-name keys "
                f"{sorted(display_keys)} — left")
            kept.extend(keys)
        else:
            # No display-name entry in the group: nothing proves an
            # alias, so nothing is removed.
            kept.extend(keys)
    return to_remove, kept, ambiguous


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Remove stale snake_case alias entries from a "
                    "booking journal (D-77). Backup first; never "
                    "re-books; never touches the booking file.")
    ap.add_argument("journal", help="booking journal path")
    ap.add_argument("--config", default=None,
                    help="slips config path (default: slips_config.json "
                    "next to this script, else the live-files location)")
    ap.add_argument("--dry-run", action="store_true",
                    help="report what would be removed; write nothing")
    args = ap.parse_args(argv)
    try:
        with open(args.journal, encoding="utf-8") as f:
            journal = booking_journal.strict_json_load(f)
    except Exception as e:
        print(f"REFUSED: journal unreadable ({args.journal}): {e}")
        return 2
    if not isinstance(journal, dict) or not isinstance(
            journal.get("slips"), dict):
        print(f"REFUSED: journal has wrong shape ({args.journal}) — "
              "never treated as empty")
        return 2
    try:
        cfg, cfg_path = _load_config(args.config)
    except Exception as e:
        print(f"REFUSED: slips config unreadable: {e} — refusing to "
              "guess which keys are aliases")
        return 2
    display_by_internal = slip_builder.display_map(cfg)
    internal_by_name = {d: i for i, d in display_by_internal.items()}
    to_remove, kept, ambiguous = plan_prune(journal, internal_by_name)
    before = len(journal["slips"])
    print(f"journal: {args.journal} ({before} entries; "
          f"config: {cfg_path})")
    for line in ambiguous:
        print(f"  ambiguous, left: {line}")
    if not to_remove:
        print(f"nothing to prune: {before} entries kept, "
              f"{len(ambiguous)} ambiguous group(s)")
        return 0
    print(f"would remove {len(to_remove)} stale alias entries: "
          f"{sorted(to_remove)}")
    if args.dry_run:
        print(f"dry-run: no backup, no write "
              f"({before} -> {before - len(to_remove)} entries)")
        return 0
    backup = args.journal + ".pre-d77-prune.bak"
    if os.path.exists(backup):
        if _sha256(backup) != _sha256(args.journal):
            print(f"REFUSED: backup already exists with different "
                  f"content ({backup}) — inspect it before re-running")
            return 2
        print(f"backup already exists with identical content: {backup}")
    else:
        shutil.copy2(args.journal, backup)
        if _sha256(backup) != _sha256(args.journal):
            print(f"REFUSED: backup verification failed ({backup}) — "
                  "nothing was written to the journal")
            return 2
        print(f"backup verified (sha256 {_sha256(backup)[:12]}…): {backup}")
    pruned = dict(journal)
    pruned["slips"] = {k: v for k, v in journal["slips"].items()
                       if k not in set(to_remove)}
    folder = os.path.dirname(os.path.abspath(args.journal))
    try:
        mode = stat.S_IMODE(os.lstat(args.journal).st_mode) & 0o777
        if os.path.islink(args.journal):
            mode = 0o644
    except OSError:
        mode = 0o644
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(
            dir=folder, prefix=".prune-journal-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(pruned, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, args.journal)
    except BaseException:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise
    print(f"pruned: {before} -> {len(pruned['slips'])} entries "
          f"(removed {len(to_remove)} stale aliases)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
