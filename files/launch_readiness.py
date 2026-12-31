"""Launch readiness gates for Tier 1 Issue 8 (K).

Purpose: keep the launch headline honest (0 of 133 rows closed) until the
133-row register is restaged at a settled head, and require complete
phone-capture evidence bound to one settled head and generation before
any of the five surfaces can read ready. Shape-only evidence never marks
a surface ready. This module never spends money, publishes, or changes a
visibility gate.

Public API:
  surface_readiness(evidence) -> dict per surface with ready, gap, has_test.
  launch_headline() -> honest launch counts and the named restage gap.
  STEP_UP_WINDOW_SECONDS = 300 (admin second-factor step-up, Peter ruling).
  LAUNCH_SURFACES, NAMED_GAPS constants.

Failures: surface_readiness never raises on malformed evidence; a
non-mapping row is reported as a named gap. Callers treat ready False as
the safe default.
"""
import os

STEP_UP_WINDOW_SECONDS = 300
LAUNCH_SURFACES = ("frontend", "backend", "user_chats", "dashboard", "god_mode")

NAMED_GAPS = {
    "frontend": (
        "Capture proof owed: signed-out phone capture of home, pricing, board "
        "categories, Featured 12 first then the adopted 51, SportyBet links on "
        "coded categories, long-name wrapping and motion video at a settled "
        "head. No phone capture exists in this branch."
    ),
    "backend": (
        "Capture proof owed: health and board feed bound to settled head, "
        "generation and response hashes, plus operator record threading into "
        "the combined production closeout record. HTTP status alone is not "
        "proof."
    ),
    "user_chats": (
        "Capture proof owed: masked signed-in user composing, editing, sending "
        "and receiving a reply with tier quota and Lagos-midnight reset shown. "
        "No transcript or draft may auto-send."
    ),
    "dashboard": (
        "Capture proof owed: signed-in dashboard copy-code and SportyBet link "
        "reload against the frozen codes file, Free Trial 24 hour code rule, "
        "and tier quota counts at a settled head."
    ),
    "god_mode": (
        "Capture proof owed: masked administrator signed-in capture proving "
        "5 minute step-up before protected actions, fresh step-up after expiry, "
        "Suspend confirmation only and Restore immediate, with no secret in "
        "frame. Live code defaults are tested at 5 minutes; capture is absent."
    ),
}

_READY_FIELDS = (
    "settled_head",
    "generation",
    "nonce",
    "phone_small",
    "phone_common",
    "artefact_hash",
    "second_reader_verdict",
    "surface_verdict",
    "surface",
)


def surface_readiness(evidence):
    """Return readiness rows for the five launch surfaces.

    Inputs: evidence is a mapping from surface name to a capture record or
    None when no capture exists.
    Outputs: dict keyed by LAUNCH_SURFACES, each value carrying ready
    (boolean), gap (string, empty only when ready), and has_test (boolean,
    true when a test exists for the code rule named by the surface).
    Failures: never raises; malformed rows are treated as gaps.
    """
    out = {}
    for name in LAUNCH_SURFACES:
        row = evidence.get(name) if isinstance(evidence, dict) else None
        missing = []
        if not isinstance(row, dict):
            missing.append("capture evidence")
        else:
            for field in _READY_FIELDS:
                value = row.get(field)
                if not value:
                    missing.append(field)
            if row.get("surface") not in (None, name):
                missing.append("surface_matches")
            if row.get("surface_verdict") not in (None, "pass"):
                missing.append("surface_verdict_pass")
            if row.get("second_reader_verdict") not in (None, "pass"):
                missing.append("second_reader_pass")
        if missing:
            gap = NAMED_GAPS[name]
            if isinstance(row, dict) and missing != ["capture evidence"]:
                gap = "phone capture record incomplete: " + ", ".join(missing)
            elif not isinstance(row, dict):
                gap = "phone capture evidence absent. " + gap
            out[name] = {
                "ready": False,
                "gap": gap,
                "has_test": name == "god_mode",
            }
        else:
            out[name] = {"ready": True, "gap": "", "has_test": True}
    return out


def launch_headline():
    """Return the honest launch headline and the named restage gap.

    Inputs: none.
    Outputs: dict with launch_closed 0, launch_total 133, tier1_formal
    '0 of 8', tier2 'unproven', and restage_gap naming why per-row
    restaging cannot be claimed here.
    Failures: none; this function reports known recorded counts only.
    """
    report = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "docs",
        "launch-readiness-restage-20261231.md",
    )
    gap = (
        "register source rows not present in this repository or package; "
        "frozen membership counts only (133 total, 65 board-blocking, "
        "68 launch-only) are recorded and no row state is invented"
    )
    if not os.path.isfile(report):
        gap += "; restage report file missing"
    return {
        "launch_closed": 0,
        "launch_total": 133,
        "tier1_formal": "0 of 8",
        "tier2": "unproven",
        "restage_gap": gap,
    }
