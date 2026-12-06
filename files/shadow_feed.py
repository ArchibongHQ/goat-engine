"""shadow_feed.py — STAGED (A7 ratification, patch P-A7-2).

Adapter from A5 scored rows (learning.py / scoring.py) to the scored-row
schema promotion_report.py consumes (see shadow.py module docstring):

  {"eventId", "family", "track", "p", "fair_prob", "odds",
   "outcome": "win"|"loss"|"push"|"half_win"|"half_loss", "date"}

Why this file exists: promotion_report.py documents a scores.json shape
that nothing in the live pipeline produces. learning.py rows carry
``p_raw`` / ``p_cal`` / ``fair`` (raw implied 1/odds — NOT de-vigged),
``market_type`` (family_outcome) and NO ``family`` / ``track`` fields;
scoring.py pick rows carry ``market_family`` but no ``track`` and no
de-vigged fair probability. Until this adapter (plus the two-line
learning.py patch in P-A7-2) lands, the promotion gate can only ever run
on hand-built synthetic scores files — no real family has ever been
scored through it.

Mapping decisions (each is a judgement call, stated so the coordinator
can overrule it):
* ``p`` = ``p_raw`` (the model's raw probability), NOT ``p_cal``. The
  promotion gate compares the MODEL's log-loss against the de-vigged
  fair; ``p_cal`` is the band-discounted claimed confidence, which would
  understate the model. ``p_cal`` is carried through as ``p_claimed``
  for the B1-style hit-rate-vs-claimed checks.
* ``fair_prob`` = the de-vigged fair probability of the picked outcome,
  supplied by the caller via ``fair_probs`` (eventId -> probability) or
  a ``fair_prob_fn(row)`` resolver. It is NEVER taken from the learning
  row's ``fair`` field: that is raw implied 1/odds, which still carries
  the book margin, and using it as the fair comparator would make the
  market look systematically worse than it is. When no resolver is
  supplied, ``fair_prob`` is None and the row counts for ROI only
  (shadow.family_stats already excludes such rows from log-loss and
  from n — the gate then fails closed, it never promotes on ROI alone).
  The de-vigged feed is B1 step (1) pool pricing's job (p_fair per
  market); until it exists, 1X2 rows can be resolved with
  grading.devig_1x2 / verify_board.devig_1x2 from events.json.
* ``outcome``: learning rows carry numeric 1/0/None; scoring grade
  letters map via _GRADE_OUTCOME. Half outcomes are NOT derivable from
  a learning row's numeric outcome — a half_win/half_loss row must
  arrive with its letter grade (``grade`` field) or it degrades to a
  full win/loss. This is a known lossy edge, recorded in findings
  entry F-074: the learning row should carry the grade letter.
* ``track``: read from the verdict (patch P-A7-2 stamps it onto
  learning rows). A row with no track is treated as "live" ONLY when
  its family is one of the 16 canonical families AND the caller passes
  ``default_track="live"``; otherwise it is "shadow" (fail closed —
  an untracked row must never be counted as live evidence for a
  promotion). The default here is "shadow".
* Rows that are not picks (``is_pick`` False — the anti-selection-bias
  candidates) are SKIPPED by default: the promotion gate scores the
  family's picks, not every candidate it could have picked. Pass
  ``include_non_picks=True`` to keep them (they have no odds, so they
  contribute log-loss only when p/fair_prob are present).

Stdlib only. No I/O, no network, no booking. Pure mapping.
"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shadow  # noqa: E402  (staging copy of the live module)

# learning.py numeric outcome -> promotion outcome word.
_NUMERIC_OUTCOME = {1: "win", 0: "loss"}
# grading.py grade letters -> promotion outcome word, verified against
# grading.py:53-54 (DECIDED/SETTLED letters) and learning.py:74
# (_OUTCOME_OF_LETTER). C3: Over 2.25 at exactly 2 goals grades
# half-loss ("U"), never half-win.
_GRADE_OUTCOME = {
    "W": "win", "L": "loss", "P": "push",
    "V": "half_win", "U": "half_loss",
}


def to_promotion_rows(learning_rows, fair_probs=None, fair_prob_fn=None,
                      default_track="shadow", include_non_picks=False):
    """Map A5 learning rows to promotion scored rows.

    ``fair_probs``: optional {eventId: de-vigged fair prob} mapping.
    ``fair_prob_fn``: optional callable(row) -> float|None, tried first.
    Returns (rows, skipped) where skipped counts input rows dropped
    (non-picks, ungraded, or unusable outcome).
    """
    fair_probs = fair_probs or {}
    out, skipped = [], 0
    for r in learning_rows or []:
        if not isinstance(r, dict):
            skipped += 1
            continue
        if not r.get("is_pick", True) and not include_non_picks:
            skipped += 1
            continue
        outcome = _outcome_word(r)
        if outcome is None:
            skipped += 1
            continue
        odds = r.get("odds")
        try:
            odds = float(odds) if odds is not None else None
        except (TypeError, ValueError):
            odds = None
        if odds is None:
            skipped += 1
            continue
        p_raw = _num(r.get("p_raw"))
        fair_prob = None
        if fair_prob_fn is not None:
            try:
                fair_prob = _num(fair_prob_fn(r))
            except Exception:
                fair_prob = None
        if fair_prob is None:
            fair_prob = _num(fair_probs.get(r.get("eventId")))
        family = r.get("family") or _family_from_market_type(r.get("market_type"))
        track = r.get("track")
        if track not in shadow.TRACKS:
            track = default_track
        out.append({
            "eventId": r.get("eventId"),
            "family": family,
            "track": track,
            "p": p_raw,
            "p_claimed": _num(r.get("p_cal")),
            "fair_prob": fair_prob,
            "odds": odds,
            "outcome": outcome,
            "date": (r.get("date") or "")[:10] or None,
        })
    return out, skipped


def _outcome_word(r):
    """Outcome word for one learning row, or None if ungraded."""
    grade = r.get("grade")
    if isinstance(grade, dict):
        letter = grade.get("outcome")
        if letter in _GRADE_OUTCOME:
            return _GRADE_OUTCOME[letter]
    if isinstance(grade, str) and grade in _GRADE_OUTCOME:
        return _GRADE_OUTCOME[grade]
    outcome = r.get("outcome")
    if outcome in _NUMERIC_OUTCOME:
        return _NUMERIC_OUTCOME[outcome]
    if isinstance(outcome, str) and outcome in _GRADE_OUTCOME:
        return _GRADE_OUTCOME[outcome]
    if isinstance(outcome, str) and outcome in (
            "win", "loss", "push", "half_win", "half_loss"):
        return outcome
    return None


def _family_from_market_type(market_type):
    """Best-effort family from a learning row's market_type
    ("family_outcome" / "candidate_x"). Returns None when the family
    cannot be recovered — the caller must supply it (P-A7-2 stamps
    ``family`` directly onto learning rows)."""
    if not isinstance(market_type, str):
        return None
    if market_type.startswith("candidate_"):
        return None
    for fam in shadow.CANONICAL_FAMILIES:
        if market_type == fam or market_type.startswith(fam + "_"):
            return fam
    return None


def _num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if v != v or v in (float("inf"), float("-inf")):
        return None
    return v
