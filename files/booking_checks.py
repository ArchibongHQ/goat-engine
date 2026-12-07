#!/usr/bin/env python3
"""Booking checks (weekly-review fix items 11, 6 Dec 2026) — pure functions.

Two rules, both fail-closed, both applied BEFORE a code is delivered:

(a) Duplicate codes: the same share code must never be delivered for two
    different slips. Bookie's share-code API is deterministic for
    identical selections: on 5 Dec the 100-odds slip and the Lottery
    ticket bound the same 5 legs and both came back Y1W4XM; the
    20,000-odds slip and Defensible 10 bound the same 2 legs and both
    came back YZ36X0. Loading either code gives one slip, not two — the
    delivered board advertised two slips that were the same slip.
    First slip to hold a code keeps it; every later slip with the same
    code is rejected (no code, reported unbooked).

(b) Zero legs bound: a slip with 0 legs bound gets no code and is
    reported as unbooked, never delivered as if booked. The booker's
    _book_one already returns codeless when no selection binds
    (match_result_10 / halves_10 on 5 Dec: code None, booked 0 — that
    part was already correct and this check keeps it correct). The hole
    this closes is the never_rebook (Overnight) path: on 5 Dec the main
    run logged Overnight as code JGH1NP, booked 4, with booked_legs []
    — the run itself bound 0 legs and carried no leg evidence, while
    codes.json still advertised "Overnight — JGH1NP — 4 legs". A
    never_rebook slip may only carry its standing code when early-pass
    booked-leg evidence is attached (early_booking.json); without that
    evidence the code is withheld, not delivered on trust.

No I/O, no imports beyond stdlib: the booker (book_main_slips.py) calls
these at two points — inside _book_one right after create_code, and in
main() over the assembled log before merge/write — and clean_codes_doc
is the defence-in-depth guard over the codes.json document itself.
"""
# Weekly-review fix 11 (6 Dec 2026).


def _code(entry):
    if not isinstance(entry, dict):
        return ""
    code = entry.get("code")
    return code if isinstance(code, str) and code else ""


def _bound_legs(entry):
    """Legs actually bound, as a list (may be empty)."""
    if not isinstance(entry, dict):
        return []
    legs = entry.get("booked_legs")
    return legs if isinstance(legs, list) else []


def _booked_count(entry):
    n = entry.get("booked") if isinstance(entry, dict) else None
    return n if isinstance(n, int) and n >= 0 else 0


def check_duplicate_codes(codes_by_slip):
    """{code: [slip, ...]} for every code claimed by more than one slip.

    codes_by_slip: {slip_name: code}. Empty codes are ignored.
    """
    seen = {}
    for slip, code in (codes_by_slip or {}).items():
        if code:
            seen.setdefault(code, []).append(slip)
    return {code: slips for code, slips in seen.items() if len(slips) > 1}


def validate_booking_log(slips, *, early_booked_legs=None, never_rebook=()):
    """Validate one run's booking log before it is merged or delivered.

    slips: {slip_name: entry} as built by book_main_slips.main().
    early_booked_legs: {slip_name: [leg, ...]} from early_booking.json
        (the early pass's bound legs for never_rebook slips).
    never_rebook: names (internal or display) of slips whose code is a
        standing early-pass code, never re-minted in this run.

    Returns (cleaned, rejections, warnings):
      cleaned: a copy of slips with every rejected code set to None and
        its error recorded; never_rebook slips that pass carry their
        early-pass booked_legs attached (evidence, not a claim).
      rejections: [{slip, code, reason}] — a code removed, never delivered.
      warnings: [{slip, code, reason}] — kept, but the record is thin
        (e.g. a freshly minted code whose booked_legs list is empty).

    Rules, in order per slip (dict order = booking order, first wins):
      1. No code -> unbooked already; nothing to reject.
      2. never_rebook + no booked_legs of its own: the run bound 0 legs
         itself, so the standing code stands only on early-pass evidence.
         With evidence: attach it (booked = len(evidence)) and keep.
         Without: reject the code.
      3. Non-never_rebook, code present, booked == 0 -> reject (0 legs
         bound; a code with 0 legs is never delivered).
      3b. Fix-round M1: non-never_rebook, code present, booked > 0 but
         booked_legs empty and no early-pass evidence -> reject (an
         unevidenced claim, not a booked slip; journaled legs are now
         stored and copied into the log by book_main_slips.py, so a
         legitimate re-run carries them).
      4. Duplicate code already kept for a different slip -> reject the
         later slip (first holder keeps the code).
    """
    early_booked_legs = early_booked_legs or {}
    never = set(never_rebook or ())
    cleaned = {}
    rejections = []
    warnings = []
    kept_codes = {}  # code -> first slip name holding it

    for name, entry in (slips or {}).items():
        entry = dict(entry) if isinstance(entry, dict) else {}
        code = _code(entry)
        if not code:
            cleaned[name] = entry
            continue
        legs = _bound_legs(entry)
        if name in never and not legs:
            evidence = early_booked_legs.get(name) or []
            if not evidence:
                entry["code"] = None
                entry["booked"] = 0
                entry["error"] = (
                    "WITHHELD (fix 11b): standing code %s has 0 legs bound "
                    "in this run and no early-pass booked-legs evidence — "
                    "code not delivered" % code)
                rejections.append({"slip": name, "code": code,
                                  "reason": "never_rebook code with 0 legs "
                                            "bound in this run and no "
                                            "early-pass evidence"})
                cleaned[name] = entry
                continue
            entry["booked_legs"] = list(evidence)
            entry["booked"] = len(evidence)
            legs = list(evidence)
        if name not in never and not legs:
            # Fix-round M1: a non-never_rebook slip may also carry
            # early-pass evidence (same source, same keying); attach it
            # instead of rejecting below.
            evidence = early_booked_legs.get(name) or []
            if evidence:
                entry["booked_legs"] = list(evidence)
                entry["booked"] = len(evidence)
                legs = list(evidence)
        if name not in never and _booked_count(entry) == 0:
            entry["code"] = None
            entry["error"] = (
                "WITHHELD (fix 11b): 0 legs bound — no code delivered "
                "(was %s)" % code)
            rejections.append({"slip": name, "code": code,
                              "reason": "0 legs bound"})
            cleaned[name] = entry
            continue
        if name not in never and _booked_count(entry) > 0 and not legs:
            # Fix-round M1: booked > 0 with an empty booked_legs list and
            # no journal/early evidence is an unevidenced claim, not a
            # booked slip. (Before this fix it was kept on a warning —
            # which is how a re-run over journaled slips re-entered every
            # slip as booked-N/legs-[]. Journaled legs are now stored in
            # the journal and copied into the skip-path log entry by
            # book_main_slips.py, so a legitimate re-run carries legs.)
            n_claimed = _booked_count(entry)
            entry["code"] = None
            entry["booked"] = 0
            entry["error"] = (
                "WITHHELD (fix 11b/M1): code %s claims %d legs bound but "
                "booked_legs is empty and no journal/early-pass evidence "
                "was attached — code not delivered"
                % (code, n_claimed))
            rejections.append({"slip": name, "code": code,
                              "reason": "booked %d legs claimed but "
                                        "booked_legs empty, no evidence"
                                        % n_claimed})
            cleaned[name] = entry
            continue
        if code in kept_codes and kept_codes[code] != name:
            first = kept_codes[code]
            entry["code"] = None
            entry["booked"] = _booked_count(entry)
            entry["error"] = (
                "WITHHELD (fix 11a): duplicate code %s already issued to "
                "%s — this slip is the same slip, not a second slip; code "
                "not delivered" % (code, first))
            rejections.append({"slip": name, "code": code,
                              "reason": "duplicate code already issued to "
                                        "%s" % first})
            cleaned[name] = entry
            continue
        kept_codes[code] = name
        if not legs and name not in never:
            warnings.append({"slip": name, "code": code,
                             "reason": "code kept but booked_legs is empty "
                                       "(%d claimed bound); log evidence thin"
                                       % _booked_count(entry)})
        cleaned[name] = entry
    return cleaned, rejections, warnings


def clean_codes_doc(codes_doc, cleaned_log, *, display=None):
    """Defence-in-depth guard over a codes.json document.

    Drops any code the validated log rejected (log entry code None) from
    both the "codes" map (set to "") and the "slips" array, and drops any
    slips-array entry with 0 legs. Entries for slips absent from the log
    (e.g. a preserved early-pass entry) are left untouched.
    Returns (doc, dropped) with dropped = [{category, code, reason}].
    """
    display = display or {}
    doc = dict(codes_doc or {})
    codes_map = dict(doc.get("codes") or {})
    slips_arr = list(doc.get("slips") or [])
    dropped = []
    for name, entry in (cleaned_log or {}).items():
        disp = display.get(name, name)
        if isinstance(entry, dict) and entry.get("code"):
            continue  # kept code: nothing to drop for this slip
        if codes_map.get(disp):
            dropped.append({"category": disp, "code": codes_map[disp],
                            "reason": "code rejected by booking validation "
                                      "(fix 11); not delivered"})
            codes_map[disp] = ""
    kept_arr = []
    for s in slips_arr:
        if not isinstance(s, dict):
            kept_arr.append(s)
            continue
        cat = s.get("category")
        # A slips-array entry with 0 legs is never delivered as booked.
        if isinstance(s.get("legs"), int) and s.get("legs") == 0 \
                and s.get("status") == "booked":
            dropped.append({"category": cat, "code": s.get("code"),
                            "reason": "slips-array entry claims booked with "
                                      "0 legs (fix 11b)"})
            continue
        if cat in codes_map and codes_map.get(cat) == "" \
                and s.get("code"):
            # Its code was rejected above: drop the array entry too.
            if not any(d.get("category") == cat for d in dropped):
                dropped.append({"category": cat, "code": s.get("code"),
                                "reason": "code rejected by booking "
                                          "validation (fix 11); not delivered"})
            continue
        kept_arr.append(s)
    doc["codes"] = codes_map
    doc["slips"] = kept_arr
    return doc, dropped
