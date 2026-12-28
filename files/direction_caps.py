#!/usr/bin/env python3
"""Slice 6 direction caps + calibration shrink (15 Dec 2026 audit).

Audit evidence (revised board, 15 Dec): 31/53 side-classifiable
picks opposed the 1X2 favourite, 18/23 Asian-handicap picks were
plus lines, Asian handicap was 33.3% of picks and no family cap
bit on slips (Top 5 handicap 60%, Lottery 42.5%). Confidence was
identity-applied while the information test measured w-hat 0.000
(n=925, CI includes 0): printed confidence claimed more than the
market with no proven incremental information.

Rules here, each printed on the slip/board, none blocking a
fixture from analysis (caps act at slip build only, replacing
lowest-ranked excess legs with story-aligned alternatives where
the caller supplies them, dropping only non-quota slips short,
and labelling quota/band slips UNMET rather than silently over):

  * opposite-favourite legs <= 50% of side-classifiable legs;
  * plus-line handicap legs <= 35% of all legs (the handicap
    family cap already in doctrine.py, narrowed to the cushion
    subset the audit measured);
  * any single market family <= 35% of all legs, except a themed
    slip's own defining family (printed, exempt by definition).

Calibration: the printed claim shrinks toward the de-vigged
market price by the information-test weight. Effective weight is
w-hat only when its CI excludes 0; while the CI includes 0 (today:
w-hat 0.000) the effective weight is 0 and the shrunk claim IS
the market price: no confidence above market is claimed. Rung
and settled family n print beside it. The engine c_hat itself is
never rewritten here; this is the honest printed claim beside it.

Harm paired recording: direction-cap with/without pairs are
recorded pending (record-only, never booked) so the cap's effect
can be settled leg-by-leg like the goals-rich feed. Identical
pairs and duplicate pairs across categories are excluded and
counted, never padded into a sample (15 Dec audit slice E: five
identical pairs and repeated categories inflated the feed).

Kill switches (0/off/false/no): GOAT_DIRECTION_CAPS master,
GOAT_DIRECTION_CAPS_OPPOSITE / _PLUS_LINE / _FAMILY per cap,
GOAT_CALIBRATION_SHRINK for the shrink stamp. Killing a switch
restores the pre-slice behaviour for that item only; the printed
note then says the cap is off, never silently absent.
"""
import json
import math
import os
import re
import stat
import tempfile

MASTER_ENV = "GOAT_DIRECTION_CAPS"
OPPOSITE_ENV = "GOAT_DIRECTION_CAPS_OPPOSITE"
PLUS_LINE_ENV = "GOAT_DIRECTION_CAPS_PLUS_LINE"
FAMILY_ENV = "GOAT_DIRECTION_CAPS_FAMILY"
SHRINK_ENV = "GOAT_CALIBRATION_SHRINK"
PAIRED_NAME = "direction_caps_paired_pending.jsonl"

OPPOSITE_CAP = 0.50
PLUS_LINE_CAP = 0.35
FAMILY_CAP = 0.35

# Themed slips whose defining family is exempt from the family cap
# (the family is the product definition; share still printed).
THEMED_FAMILY_EXEMPT = {
    "match_result_10": {"1x2", "double_chance", "draw_no_bet"},
    "halves_10": {"halves", "second_half_goals", "first_half_goals",
                  "both_halves", "half_goals"},
    "corners_10": {"corners", "corner_totals", "team_corners"},
    "xg_10": set(),  # xG is a data slice, not a family: no exemption
    "three_odds": {"totals", "asian_totals", "over_under"},
    "goal_rush": {"totals", "asian_totals", "over_under",
                  "team_totals", "btts", "goal_bounds"},
    "clean_sheet": {"clean_sheet"},
}

_IMPLIED_RE = re.compile(
    r"margin-removed implied H\s*([\d.]+)%\s*/\s*D\s*([\d.]+)%"
    r"\s*/\s*A\s*([\d.]+)%")
_PLUS_RE = re.compile(r"\(\+([\d.]+)\)")
_MINUS_RE = re.compile(r"\(-([\d.]+)\)")
_HCP_COLON_RE = re.compile(r"\((\d+):(\d+)\)")


def _on(env, name):
    val = (os.environ if env is None else env).get(name)
    if val is None:
        return True
    return str(val).strip().lower() not in ("0", "off", "false", "no", "")


def enabled(env=None):
    return _on(env, MASTER_ENV)


def shrink_enabled(env=None):
    return _on(env, SHRINK_ENV)


def _num(x):
    if isinstance(x, bool) or x is None:
        return None
    try:
        out = float(x)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def family_of(leg):
    if not isinstance(leg, dict):
        return None
    ref = leg.get("ref") if isinstance(leg.get("ref"), dict) else {}
    fam = (leg.get("market_family") or leg.get("family")
           or ref.get("family"))
    if fam:
        return str(fam).strip().lower().replace(" ", "_").replace("-", "_")
    market = str(leg.get("market") or "").lower()
    if "asian handicap" in market or market == "handicap":
        return "asian_handicap"
    return None


def side_of(leg):
    """Home/away/draw side a leg backs, or None when neutral.

    Double chance "Home or Draw" backs home (draw is the cover);
    "Draw or Away" backs away. Totals/BTTS/excluded-goals outcomes
    carry no side and stay unclassifiable, never guessed."""
    if not isinstance(leg, dict):
        return None
    outcome = str(leg.get("outcome") or "").strip().lower()
    if not outcome:
        return None
    # Team-total markets name the side in the market, not outcome:
    # "Home O/U Over 1.5" backs home (audit slice A classified
    # team totals by side exactly this way).
    market = str(leg.get("market") or "").strip().lower()
    if market.startswith("home "):
        return "home"
    if market.startswith("away "):
        return "away"
    has_home = outcome.startswith("home") or " home" in outcome
    has_away = outcome.startswith("away") or " away" in outcome
    if has_home and not has_away:
        return "home"
    if has_away and not has_home:
        return "away"
    if outcome == "draw":
        return "draw"
    return None


def favourite_side(leg):
    """1X2 favourite side from stamped fields or the evaluated
    1X2 implied reason; None when the board never recorded it."""
    if not isinstance(leg, dict):
        return None
    for key in ("favourite_side", "favorite_side",
                "market_favourite_side", "favourite_1x2_side"):
        val = str(leg.get(key) or "").strip().lower()
        if val in ("home", "away", "draw"):
            return val
    fam = (leg.get("evaluated_families") or {}).get("1x2") or {}
    match = _IMPLIED_RE.search(str(fam.get("reason") or ""))
    if match:
        probs = {"home": float(match.group(1)),
                 "draw": float(match.group(2)),
                 "away": float(match.group(3))}
        return max(probs, key=probs.get)
    return None


def plus_line(leg):
    """True/False for a handicap cushion line, None non-handicap.

    "Away (+1.5)" is a plus line; "Home (-0.5)" and "Away (0)" are
    not. 3-way "Away (0:1)" gives the away side a goal start: plus.
    "Home (3:0)" gives home three: plus for home, and the outcome
    side is home, so plus. Specifier hcp=+1.5 / hcp=0:1 mirrors."""
    if not isinstance(leg, dict):
        return None
    fam = family_of(leg)
    outcome = str(leg.get("outcome") or "")
    spec = str(leg.get("specifier") or "")
    is_hcp = fam in ("asian_handicap", "ah", "handicap",
                     "handicap_3way", "result_handicap") \
        or "hcp=" in spec
    if not is_hcp:
        return None
    if _PLUS_RE.search(outcome):
        return True
    if _MINUS_RE.search(outcome):
        return False
    colon = _HCP_COLON_RE.search(outcome)
    if colon:
        home_start, away_start = int(colon.group(1)), int(colon.group(2))
        side = side_of(leg)
        if side == "home":
            return home_start > away_start
        if side == "away":
            return away_start > home_start
        return home_start != away_start
    if "hcp=" in spec:
        raw = spec.split("hcp=", 1)[1].split("&")[0].strip()
        if ":" in raw:
            parts = raw.split(":")
            try:
                return int(parts[0]) != int(parts[1])
            except ValueError:
                return None
        val = _num(raw)
        if val is not None:
            return val > 0
    if re.search(r"\(0(?:\.0)?\)", outcome):
        return False
    return None


def classify(leg):
    side = side_of(leg)
    favourite = favourite_side(leg)
    opposite = None
    if side in ("home", "away") and favourite in ("home", "away"):
        opposite = side != favourite
    return {"side": side, "favourite_side": favourite,
            "opposite_favourite": opposite,
            "plus_line": plus_line(leg), "family": family_of(leg)}


def favourite_map_from_events(events):
    """eventId -> 1X2 favourite side from the events inventory
    (shortest 1X2 price; the audit classified direction exactly
    this way). Missing/short inventories stay missing."""
    rows = events.get("events") if isinstance(events, dict) else events
    out = {}
    for event in rows or []:
        if not isinstance(event, dict) or not event.get("eventId"):
            continue
        markets = ((event.get("odds") or {}).get("markets")
                   or event.get("markets") or [])
        for market in markets:
            if str(market.get("name") or "").strip().lower() != "1x2":
                continue
            outcomes = market.get("outcomes") or {}
            priced = {str(k).strip().lower(): _num(v)
                      for k, v in outcomes.items()}
            priced = {k: v for k, v in priced.items()
                      if k in ("home", "draw", "away")
                      and v is not None and v > 1.0}
            if priced:
                out[str(event["eventId"])] = min(priced,
                                                  key=priced.get)
            break
    return out


def stamp_direction(leg):
    """Stamp direction fields on a verdict/leg in place."""
    if isinstance(leg, dict):
        leg.update(classify(leg))
    return leg


def _shares(legs):
    rows = [classify(l) for l in legs or []]
    classifiable = [r for r in rows
                    if r["opposite_favourite"] is not None]
    opposite = sum(1 for r in classifiable if r["opposite_favourite"])
    plus = sum(1 for r in rows if r["plus_line"])
    families = {}
    for r in rows:
        if r["family"]:
            families[r["family"]] = families.get(r["family"], 0) + 1
    n = len(rows)
    max_family = max(families.items(), key=lambda kv: kv[1],
                     default=(None, 0))
    return {
        "legs": n, "classifiable": len(classifiable),
        "opposite": opposite,
        "opposite_share": (opposite / len(classifiable)
                           if classifiable else None),
        "plus_line": plus,
        "plus_line_share": (plus / n if n else None),
        "families": families,
        "max_family": max_family[0], "max_family_n": max_family[1],
        "max_family_share": (max_family[1] / n if n else None),
    }


def _violations(legs, exempt_families, env):
    """[(kind, excess_count)] for caps currently breached."""
    shares = _shares(legs)
    out = []
    if _on(env, OPPOSITE_ENV) and shares["classifiable"]:
        allowed = int(math.floor(OPPOSITE_CAP
                                 * shares["classifiable"] + 1e-9))
        if shares["opposite"] > allowed:
            out.append(("opposite", shares["opposite"] - allowed))
    if _on(env, PLUS_LINE_ENV) and shares["legs"]:
        allowed = int(math.floor(PLUS_LINE_CAP * shares["legs"]
                                 + 1e-9))
        if shares["plus_line"] > allowed:
            out.append(("plus_line", shares["plus_line"] - allowed))
    if _on(env, FAMILY_ENV) and shares["legs"]:
        allowed = int(math.floor(FAMILY_CAP * shares["legs"] + 1e-9))
        for fam, count in shares["families"].items():
            if fam in (exempt_families or set()):
                continue
            if count > allowed:
                out.append(("family:" + fam, count - allowed))
    return out


def _is_violator(leg, kind):
    row = classify(leg)
    if kind == "opposite":
        return bool(row["opposite_favourite"])
    if kind == "plus_line":
        return bool(row["plus_line"])
    if kind.startswith("family:"):
        return row["family"] == kind.split(":", 1)[1]
    return False


def apply_direction_caps(legs, alternatives, preserve_count=False,
                         exempt_families=None, env=None):
    """Enforce the three caps on one slip's ranked legs.

    Lowest-ranked violating legs are replaced by alternatives that
    do not create a new violation; without a usable alternative a
    non-quota slip books short (leg dropped, counted) and a
    quota/band slip (preserve_count) keeps its count with the cap
    labelled UNMET. Returns (legs, record); input not mutated."""
    legs = list(legs or [])
    record = {"before": _shares(legs), "replaced": 0, "dropped": 0,
              "caps": {"opposite": OPPOSITE_CAP,
                       "plus_line": PLUS_LINE_CAP,
                       "family": FAMILY_CAP},
              "exempt_families": sorted(exempt_families or set())}
    if not enabled(env) or not legs:
        record["disabled"] = not enabled(env)
        record["after"] = record["before"]
        record["caps_met"] = not _violations(
            legs, exempt_families, env) if legs else True
        return legs, record
    alts = list(alternatives or [])
    out = list(legs)
    guard = 0
    while guard < 4 * len(legs) + 8:
        guard += 1
        violations = _violations(out, exempt_families, env)
        if not violations:
            break
        kind = violations[0][0]
        idx = next((i for i in range(len(out) - 1, -1, -1)
                    if _is_violator(out[i], kind)), None)
        if idx is None:
            break
        in_slip = {l.get("eventId") for l in out}
        replacement = None
        # Final-1710 audit: preserve_count means quota/band slip; a
        # higher-odds replacement raises the combined product out
        # of its band (100 odds 472.06, 1000 odds 5001.20). Band-
        # preserving replacements never raise the product: among
        # strict improvements at or below the displaced odds take
        # the highest odds (closest product, rank breaks ties);
        # with none the cap labels UNMET below.
        displaced_odds = _num(out[idx].get("odds"))
        improving = []
        for pos, alt in enumerate(alts):
            if alt.get("eventId") in in_slip:
                continue
            if preserve_count and (displaced_odds is None
                                   or (_num(alt.get("odds")) or 0)
                                   > displaced_odds):
                continue
            trial = list(out)
            trial[idx] = alt
            # Accept only a strict improvement: fewer total excess.
            if sum(e for _, e in _violations(trial, exempt_families,
                                             env)) < \
                    sum(e for _, e in violations):
                improving.append((pos, alt))
                if not preserve_count:
                    break
        if improving:
            if preserve_count:
                replacement = max(
                    improving,
                    key=lambda pa: (_num(pa[1].get("odds")) or 0,
                                    -pa[0]))[1]
            else:
                replacement = improving[0][1]
        if replacement is not None:
            alts.remove(replacement)
            out[idx] = replacement
            record["replaced"] += 1
        elif preserve_count:
            break  # labelled UNMET below, count preserved
        elif all(any(_is_violator(l, k) for k, _ in violations)
                 for l in out):
            # Every remaining leg violates a cap (e.g. a one-family
            # slip is 100% family at any size, and a two-leg slip
            # allows floor(0.35 * 2) = 0 family legs): dropping can
            # only meet the caps by emptying the slip. Non-quota
            # slips book short, never skipped, so keep the legs
            # and label UNMET below instead of dropping to zero.
            break
        else:
            del out[idx]
            record["dropped"] += 1
            if not out:
                break
    record["after"] = _shares(out)
    record["caps_met"] = not _violations(out, exempt_families, env)
    return out, record


def caps_note(name, record):
    """One printed line per slip: shares against caps, always."""
    if record.get("disabled"):
        return ("direction caps OFF (GOAT_DIRECTION_CAPS killed): "
                "opposite-favourite / plus-line / family shares "
                "not capped on this slip")
    after = record.get("after") or {}
    before = record.get("before") or {}
    opp = ("%d/%d classifiable" % (after.get("opposite", 0),
                                   after.get("classifiable", 0))
           if after.get("classifiable") else "0 classifiable")
    fam = after.get("max_family")
    fam_text = ("family %s %d/%d" % (fam, after.get("max_family_n", 0),
                                     after.get("legs", 0))
                if fam else "family none")
    if after.get("max_family") in (record.get("exempt_families")
                                   or []):
        fam_text += " (themed, exempt)"
    text = ("direction caps: opposite-favourite %s (cap %.0f%%), "
            "plus-line %d/%d (cap %.0f%%), %s (cap %.0f%%)"
            % (opp, OPPOSITE_CAP * 100, after.get("plus_line", 0),
               after.get("legs", 0), PLUS_LINE_CAP * 100, fam_text,
               FAMILY_CAP * 100))
    if record.get("replaced") or record.get("dropped"):
        text += ("; %d replaced, %d dropped from %d legs to meet "
                 "caps" % (record["replaced"], record["dropped"],
                           before.get("legs", 0)))
    if not record.get("caps_met", True):
        text += ("; UNMET: no story-aligned alternative inside the "
                 "caps, kept and labelled rather than silently over")
    return text


def calibration_shrink(confidence_pct, market_pct, w_hat=None,
                       w_ci=None, rung=None, family_n=None):
    """Printed claim shrunk toward the de-vigged market price.

    Effective weight is w-hat only when its CI excludes 0; a CI
    including 0 (or no w-hat at all) narrows the claim to the
    market price itself. Missing market price stays missing:
    the claim is labelled unshrunk, never invented."""
    conf = _num(confidence_pct)
    market = _num(market_pct)
    if market is not None and market <= 1.0:
        market *= 100.0
    w = _num(w_hat)
    ci_lo = _num(w_ci[0]) if isinstance(w_ci, (list, tuple)) \
        and w_ci else None
    effective = 0.0
    if w is not None and ci_lo is not None and ci_lo > 0:
        effective = min(1.0, max(0.0, w))
    shrunk = None
    if conf is not None and market is not None:
        shrunk = round(market + effective * (conf - market), 2)
    if market is None:
        claim = ("market price missing: confidence unshrunk and "
                 "unclaimed against the market")
    elif effective == 0.0:
        claim = ("no confidence above market claimed (w-hat CI "
                 "includes 0); printed claim is the de-vigged "
                 "market price")
    else:
        claim = ("confidence shrunk toward market at proven "
                 "w-hat %.3f" % effective)
    printed = ("calibration rung %s, family n=%s, w-hat %s, "
               "market-shrunk claim %s"
               % (rung or "unmapped",
                  family_n if family_n is not None else "unknown",
                  ("%.3f" % w) if w is not None else "unknown",
                  ("%.1f%%" % shrunk) if shrunk is not None
                  else "unavailable"))
    return {"confidence_pct": conf, "market_pct": market,
            "w_hat": w, "w_ci": list(w_ci) if w_ci else None,
            "effective_w": effective,
            "shrunk_confidence_pct": shrunk,
            "rung": rung, "family_n": family_n,
            "claim": claim, "printed": printed}


def _leg_key(leg):
    if not isinstance(leg, dict):
        return None
    return (str(leg.get("eventId")), str(leg.get("market")),
            str(leg.get("outcome")), str(leg.get("specifier")))


def _pair_rows(date, category, with_legs, without_legs):
    """Informative with/without pairs only: shared legs pair with
    themselves and are excluded (diff 0 by construction carries no
    information about the cap); differing legs pair in order."""
    without_by_id = {}
    for leg in without_legs or []:
        without_by_id.setdefault(str(leg.get("eventId")),
                                 []).append(leg)
    with_rest, used, identical = [], set(), 0
    for leg in with_legs or []:
        bucket = without_by_id.get(str(leg.get("eventId")))
        match = None
        if bucket:
            for cand in bucket:
                if _leg_key(cand) == _leg_key(leg):
                    match = cand
                    break
        if match is not None:
            bucket.remove(match)
            used.add(id(match))
            identical += 1
        else:
            with_rest.append(leg)
    without_rest = [l for l in without_legs or [] if id(l) not in used]
    rows = []
    for slot, (w, wo) in enumerate(zip(with_rest, without_rest)):
        rows.append({
            "date": str(date), "category": category, "slot": slot,
            "kind": "direction_caps", "status": "pending",
            "source": "live", "informative": True,
            "with": {"eventId": str(w.get("eventId")),
                     "market": w.get("market"),
                     "outcome": w.get("outcome"),
                     "specifier": w.get("specifier"),
                     "odds": _num(w.get("odds"))},
            "without": {"eventId": str(wo.get("eventId")),
                        "market": wo.get("market"),
                        "outcome": wo.get("outcome"),
                        "specifier": wo.get("specifier"),
                        "odds": _num(wo.get("odds"))},
        })
    return rows, identical


def _atomic_write_text(path, text):
    """Write text to path through an exclusive temp inode.

    Inputs: target path and the full text. Outputs: none. Failure
    behaviour: the temp is an exclusive mkstemp inode in the target
    folder, so a planted link at the old fixed temp name or at the
    target is never written through. Existing permission bits are
    preserved with special bits masked, a new file gets 0o644, and
    a failed write removes only its own temp, keeps the old target,
    and re-raises. No folder is created, so a missing target
    folder raises as the old fixed name open did.
    """
    folder = os.path.dirname(os.path.abspath(path))
    try:
        st = os.lstat(path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder,
                               prefix=".direction-caps-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def record_direction_paired(run_dir, date, category, with_legs,
                            without_legs, env=None):
    """Record direction-cap with/without pairs pending, record-only.

    Idempotent per (date, category); an identical pair already
    recorded under another category the same date is a duplicate
    and is excluded, counted, never double-counted as a unit."""
    if not enabled(env) or not run_dir:
        return None
    rows, identical = _pair_rows(date, category, with_legs,
                                 without_legs)
    path = os.path.join(run_dir, PAIRED_NAME)
    kept = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    kept.append(json.loads(line))
    kept = [r for r in kept
            if not (r.get("date") == str(date)
                    and r.get("category") == category)]
    seen = {(_leg_key(r.get("with")), _leg_key(r.get("without")))
            for r in kept if r.get("date") == str(date)}
    fresh, duplicates = [], 0
    for row in rows:
        key = (_leg_key(row["with"]), _leg_key(row["without"]))
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        fresh.append(row)
    text = "".join(json.dumps(row, sort_keys=True) + "\n"
                   for row in kept + fresh)
    _atomic_write_text(path, text)
    return {"category": category, "paired": len(fresh),
            "identical_excluded": identical,
            "duplicates_excluded": duplicates, "path": path}
