#!/usr/bin/env python3
"""Rebook proof refresh: checklist fingerprint + bundle commitment.

17 Dec 2026 defect: a lottery rebook changed slips.json after the
checklist ran, so the checklist fingerprint no longer matched the
shipped slips, and the bundle ledger latest entry stayed the morning
board (77 picks) while the revised board shipped 74 selections.
Delivery gates read checklist items only, so the stale proof passed.

Rule: after any rebook, before delivery, the proof records must
describe the board being shipped. ``ensure_current`` verifies the
checklist fingerprint against verdicts.json/slips.json and the
ledger latest commitment against the current selections; on any
mismatch it re-commits the bundle (superseding visibly in the hash
chain) and re-runs the checklist, then verifies again. Anything
still stale is returned as problems and delivery withholds.

The merged booking record is written through an exclusive temp inode
in the run folder and moved onto its target with os.replace, so a
name planted at the old fixed temp path is never written through.

CLI (manual rebook path):
    python3 rebook_commit.py --run-dir <run folder> [--date YYYY-MM-DD]
    python3 rebook_commit.py --run-dir <run folder> --check-only
"""
import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import board_generation  # noqa: E402


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _date(run_dir, date=None):
    if date:
        return date
    base = os.path.basename(os.path.normpath(run_dir))
    return base if re.fullmatch(r"\d{4}-\d{2}-\d{2}", base) else None


def _verdicts(run_dir):
    path = os.path.join(run_dir, "verdicts.json")
    if not os.path.exists(path):
        return None
    doc = _load(path)
    return doc["verdicts"] if isinstance(doc, dict) else doc


def _codes_booking_mismatches(run_dir, date):
    """(name, codes_code, booking_code) where codes.json and the
    booking file disagree. A rebook that updates codes.json only
    leaves this drift; the evening checklist then FAILs book-verify
    on bookkeeping, not on the delivered board (17 Dec 2026)."""
    if not date:
        return []
    codes_path = os.path.join(run_dir, "codes.json")
    booking_path = os.path.join(run_dir, "booking_%s.json" % date)
    if not (os.path.exists(codes_path) and os.path.exists(booking_path)):
        return []
    try:
        codes_doc = _load(codes_path)
        codes = codes_doc.get("codes") or {}
        slips = _load(booking_path).get("slips") or {}
    except (OSError, ValueError, AttributeError):
        return []
    # The booking key is the builder name ("Corners 10 (4 legs)")
    # while codes.json is keyed by the booked title ("Corners
    # 10"); matching on the key alone missed that drift entirely
    # (18 Dec 2026). Match by title, display name and category.
    by_category = {}
    for item in codes_doc.get("slips") or []:
        if isinstance(item, dict) and item.get("category"):
            by_category[item["category"]] = item.get("code")
    out = []
    for name, entry in slips.items():
        entry = entry or {}
        code = None
        for key in (name, entry.get("title"),
                    entry.get("display_name")):
            if key and codes.get(key):
                code = codes[key]
                break
        if not code and entry.get("category"):
            code = by_category.get(entry["category"])
        booked = entry.get("code")
        if code and booked and code != booked:
            out.append((entry.get("title")
                        or entry.get("display_name") or name,
                        code, booked))
    return out


def _exact_legs_by_category(run_dir):
    for path in (os.path.join(run_dir, "slips_config.json"),
                 os.path.join(HERE, "slips_config.json")):
        try:
            cfg = _load(path)
        except (OSError, ValueError, AttributeError):
            continue
        out = {}
        for cat in cfg.get("categories") or []:
            exact = (cat.get("build") or {}).get("exact_legs")
            if isinstance(exact, int) and exact > 0:
                out[cat.get("name")] = exact
        return out
    return {}


def _booking_integrity_problems(run_dir, date):
    """Booked truth checks on the booking record itself.

    Achieved odds must recompute from booked legs only, booked
    must equal the booked leg count, a short slip must carry an
    explicit shortfall, the dropped-leg ledger must match the
    unmatched records, and exact-leg categories (Steady 2 = 2)
    must book exactly that many legs."""
    if not date:
        return []
    path = os.path.join(run_dir, "booking_%s.json" % date)
    if not os.path.exists(path):
        return []
    try:
        slips = _load(path).get("slips") or {}
    except (OSError, ValueError, AttributeError):
        return []
    exact_by_cat = _exact_legs_by_category(run_dir)
    problems = []
    for name, entry in slips.items():
        entry = entry or {}
        if not entry.get("code"):
            continue
        label = entry.get("title") or entry.get("display_name") \
            or name
        legs = entry.get("booked_legs")
        if isinstance(legs, list) and legs:
            if entry.get("booked") != len(legs):
                problems.append(
                    "%s booked count %s != %d booked leg(s); "
                    "reconcile before delivery"
                    % (label, entry.get("booked"), len(legs)))
            total = 1.0
            computable = True
            for leg in legs:
                odds = (leg or {}).get("bound_odds")
                if not isinstance(odds, (int, float)) or odds <= 0:
                    computable = False
                    break
                total *= float(odds)
            if computable and entry.get("totalOdds") is not None \
                    and abs(round(total, 2)
                            - float(entry["totalOdds"])) > 0.01:
                problems.append(
                    "%s totalOdds %s does not recompute from "
                    "booked legs (%.2f); achieved odds must come "
                    "from booked legs only"
                    % (label, entry.get("totalOdds"),
                       round(total, 2)))
        requested = entry.get("requested")
        booked = entry.get("booked")
        if isinstance(requested, int) and isinstance(booked, int) \
                and booked < requested \
                and not entry.get("shortfall"):
            problems.append(
                "%s ships %d/%d legs with no explicit shortfall"
                % (label, booked, requested))
        dropped = entry.get("dropped_legs")
        unmatched = entry.get("unmatched") or []
        if isinstance(dropped, list) and len(dropped) != len(unmatched):
            problems.append(
                "%s dropped_legs ledger has %d entr(ies) for %d "
                "unmatched drop(s); ledger must name every "
                "dropped leg and reason"
                % (label, len(dropped), len(unmatched)))
        exact = exact_by_cat.get(entry.get("category"))
        if exact and booked != exact:
            problems.append(
                "%s must book exactly %d legs, booked %s"
                % (label, exact, booked))
    return problems


def reconcile_booking(run_dir, date=None):
    """Merge rebook booking entries into the main booking file.

    For each codes/booking mismatch, find a rebook booking record
    (a subdirectory booking_<date>.json) carrying the codes.json
    code, merge that slip entry verbatim, keep the superseded entry
    under superseded_entry for audit, and write atomically. No
    matching record means fail closed: nothing is rewritten and the
    mismatch is returned as a problem. Delivered codes never change
    meaning here; the booking record is brought to delivered truth.
    """
    date = _date(run_dir, date)
    mismatches = _codes_booking_mismatches(run_dir, date)
    booking_path = os.path.join(run_dir, "booking_%s.json" % date)
    if not mismatches:
        # Codes agree but the drop summary may still be stale from
        # an earlier partial merge; recompute it in place.
        if not os.path.exists(booking_path):
            return []
        booking = _load(booking_path)
        total = sum(len((e or {}).get("unmatched", []))
                    for e in (booking.get("slips") or {}).values())
        if (booking.get("drop_summary") or {}).get("instances") == total \
                and len(booking.get("drops") or []) == total:
            return []
    else:
        booking = _load(booking_path)
    try:
        generation_id = board_generation.resolve_from_files(
            run_dir, ("verdicts.json", "slips.json", "codes.json"))
    except board_generation.GenerationConflict as exc:
        return ["generation identity conflict: %s" % exc]
    problems = []
    for name, code, booked in mismatches:
        found = None
        for sub in sorted(os.listdir(run_dir)):
            cand = os.path.join(run_dir, sub,
                                "booking_%s.json" % date)
            if not os.path.isfile(cand):
                continue
            try:
                entry = (_load(cand).get("slips") or {}).get(name)
            except (OSError, ValueError, AttributeError):
                continue
            if entry and entry.get("code") == code:
                found = dict(entry)
                found["reconciled_from"] = os.path.join(
                    sub, "booking_%s.json" % date)
                break
        if found is None:
            problems.append(
                "booking file stale for %s: codes.json %s != booking "
                "%s and no rebook booking record carries %s; "
                "reconcile before delivery" % (name, code, booked, code))
            continue
        if generation_id:
            try:
                board_generation.stamp_document(found, generation_id)
            except board_generation.GenerationConflict as exc:
                problems.append(str(exc))
                continue
        found["superseded_entry"] = booking["slips"][name]
        booking["slips"][name] = found
    if problems:
        return problems
    # Drop summary follows the merged entries: book-live reconciles
    # it against unmatched records, so a stale summary FAILs the
    # evening rerun on drift again.
    unmatched = []
    for entry in booking["slips"].values():
        unmatched += [u for u in (entry or {}).get("unmatched", [])
                      if isinstance(u, dict)]
    tuples = {(str(u.get("eventId") or ""),
               str(u.get("market_id") or u.get("market") or ""),
               str(u.get("specifier") or ""),
               str(u.get("outcome") or "")) for u in unmatched}
    by_reason = {}
    for u in unmatched:
        by_reason[u.get("reason")] = by_reason.get(u.get("reason"), 0) + 1
    conflict = board_generation.find_generation_conflict(
        booking, "booking document")
    if not conflict:
        stale = board_generation.stale_preserved_entries(
            booking.get("slips") or {}, generation_id)
        if stale:
            conflict = (
                "preserved booking entry generation is not "
                "proven for current generation in: %s"
                % ", ".join(sorted(stale)))
    if conflict:
        board_generation.strip_generation_keys(booking)
        booking["generation_conflict"] = conflict
    elif generation_id:
        board_generation.strip_generation_keys(booking)
        booking["generation_id"] = generation_id
    booking["drops"] = unmatched
    booking["drop_summary"] = {
        "unique_tuples": len(tuples),
        "instances": len(unmatched),
        "fixtures": len({str(u["eventId"]) for u in unmatched
                         if u.get("eventId")}),
        "mint_instances": sum(1 for u in unmatched
                              if u.get("stage") == "mint"),
        "by_reason": by_reason}
    folder = os.path.dirname(os.path.abspath(booking_path))
    try:
        mode = stat.S_IMODE(os.lstat(booking_path).st_mode) & 0o777
        if os.path.islink(booking_path):
            mode = 0o644
    except OSError:
        mode = 0o644
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(
            dir=folder, prefix=".rebook-booking-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(booking, f, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, booking_path)
    except BaseException:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise
    return []


def verify(run_dir, date=None):
    """Problems where proof records do not describe the current board.

    Empty when current, and empty when no board artifacts exist yet
    (the checklist-absent delivery gate owns that refusal)."""
    date = _date(run_dir, date)
    problems = []
    for name, code, booked in _codes_booking_mismatches(run_dir, date):
        problems.append(
            "booking file stale for %s: codes.json %s != booking %s "
            "(rebook updated codes only); reconcile the booking "
            "record before delivery" % (name, code, booked))
    problems += _booking_integrity_problems(run_dir, date)
    if date:
        _bp = os.path.join(run_dir, "booking_%s.json" % date)
        if os.path.exists(_bp):
            try:
                _booking = _load(_bp)
                _total = sum(len((e or {}).get("unmatched", []))
                             for e in (_booking.get("slips")
                                       or {}).values())
                _inst = (_booking.get("drop_summary")
                         or {}).get("instances")
                if _inst is not None and _inst != _total:
                    problems.append(
                        "booking drop_summary stale: summary says %s "
                        "instance(s), unmatched records %s; "
                        "reconcile before delivery" % (_inst, _total))
            except (OSError, ValueError, AttributeError):
                pass
    # A full board (verdicts + slips) must carry both proofs; a
    # partial folder is an early or notice send and the existing
    # checklist gate owns that refusal.
    full_board = all(os.path.exists(os.path.join(run_dir, name))
                     for name in ("verdicts.json", "slips.json"))
    checklist_path = os.path.join(run_dir, "checklist.json")
    if os.path.exists(checklist_path):
        try:
            fp = _load(checklist_path).get("board_fingerprint") or {}
        except (OSError, ValueError) as e:
            return ["checklist.json unreadable (%s)" % e]
        for key in ("verdicts", "slips"):
            entry = fp.get(key) or {}
            fname = entry.get("file")
            if not fname or os.path.basename(fname) != fname:
                # No fingerprint for a board file that exists proves
                # nothing about it; that is stale, never a pass.
                if full_board:
                    problems.append(
                        "checklist fingerprint has no %s entry; "
                        "re-run the checklist on the current board" % key)
                continue
            path = os.path.join(run_dir, fname)
            if not os.path.exists(path):
                problems.append("%s missing, checklist fingerprint "
                                "unverifiable" % fname)
            elif entry.get("sha256") != _sha256(path):
                problems.append(
                    "%s changed after the checklist ran (rebook?); "
                    "checklist fingerprint is stale" % fname)
    ledger_path = os.path.join(run_dir, "bundle_ledger.jsonl")
    if date:
        verdicts = _verdicts(run_dir)
        if (verdicts is not None and full_board
                and not os.path.exists(ledger_path)):
            # A shipped board with no commitment at all has no
            # ledger proof; refresh commits it, never pass silently.
            problems.append("bundle ledger absent; no commitment for "
                            "the current board")
        elif verdicts is not None and os.path.exists(ledger_path):
            import daily_bundle_ledger as ledger
            import p0_live
            try:
                entries = ledger.load_entries(ledger_path)
            except ValueError as e:
                return problems + ["bundle ledger unreadable (%s)" % e]
            problems += ["bundle ledger chain: " + p
                         for p in ledger.verify_chain(entries)]
            bundle = p0_live.board_bundle(verdicts, date)
            latest = ledger.latest(entries, ledger.COMMITMENT, date)
            if latest is None:
                problems.append("bundle ledger has no commitment for %s"
                                % date)
            elif latest.get("bundle_hash") != ledger.bundle_hash(bundle):
                problems.append(
                    "bundle ledger latest commitment is stale: %s picks "
                    "committed, current board has %d selections; "
                    "re-commit after the rebook"
                    % (latest.get("picks"), len(bundle["picks"])))
    return problems


def _run_checklist(run_dir, date):
    cmd = [sys.executable, os.path.join(HERE, "run_checklist.py"),
           run_dir, "--final"]
    verifier = os.path.join(
        run_dir, "engine_selfcheck_result_%s.json" % date)
    if date and os.path.exists(verifier):
        cmd += ["--verifier", os.path.basename(verifier)]
    booking = os.path.join(run_dir, "booking_%s.json" % date)
    if date and os.path.exists(booking):
        cmd += ["--booking", os.path.basename(booking)]
    # Carry forward a ship-with-fail reason already recorded
    # for this board. The rerun refreshes proof records; it
    # must not silently drop a disclosed non-blocking fail
    # decision and then withhold on its own omission. The
    # checklist still decides: blocking fails never ship.
    try:
        prior = _load(os.path.join(run_dir, "checklist.json"))
        reason = ((prior.get("final_gate") or {})
                  .get("ship_with_fail_reason"))
    except Exception:  # noqa: BLE001 - no recorded reason
        reason = None
    if reason:
        cmd += ["--ship-with-fail", str(reason)]
    return subprocess.run(cmd, capture_output=True, text=True).returncode


def refresh(run_dir, date=None, runner=None):
    """Re-commit the bundle, re-run the checklist, verify. Problems
    list out; empty means the proof describes the shipped board."""
    date = _date(run_dir, date)
    verdicts = _verdicts(run_dir)
    if not date or verdicts is None:
        return ["cannot refresh proof: no board date or verdicts.json "
                "in %s" % run_dir]
    import p0_live
    problems = reconcile_booking(run_dir, date)
    if problems:
        return problems
    try:
        p0_live.bundle_commit(verdicts, date, run_dir)
    except (OSError, ValueError) as e:
        return ["bundle re-commit failed: %s" % e]
    rc = (runner or _run_checklist)(run_dir, date)
    if rc != 0:
        return ["checklist re-run after rebook exited %s; board "
                "withheld until run_checklist.py --final passes" % rc]
    return verify(run_dir, date)


def ensure_current(run_dir, date=None, runner=None):
    """Delivery-gate entry: refresh stale proof once, else withhold."""
    problems = verify(run_dir, date)
    if not problems:
        return []
    if not (os.path.exists(os.path.join(run_dir, "verdicts.json"))
            and os.path.exists(os.path.join(run_dir, "slips.json"))):
        return problems
    return refresh(run_dir, date, runner=runner)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--date", default=None)
    ap.add_argument("--check-only", action="store_true",
                    help="verify only; never re-commit or re-run")
    args = ap.parse_args(argv)
    problems = (verify(args.run_dir, args.date) if args.check_only
                else ensure_current(args.run_dir, args.date))
    for p in problems:
        print("rebook_commit: STALE -- " + p, file=sys.stderr)
    if problems:
        return 1
    print("rebook_commit: OK -- checklist fingerprint and bundle "
          "ledger describe the current board in " + args.run_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
