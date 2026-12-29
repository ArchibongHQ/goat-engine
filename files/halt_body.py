"""Halt body guard: rehearsal first, refuses codes zero, no lift here.

Purpose: the one guard a shipping cron body would run first once body
application is approved. Landing this module wires no body and lifts
nothing. It fails closed in every mode this slice offers.

Peter approved the checker contract on 29 Dec 2026 at 10:44 Nigerian
time, in these exact words: "Approve all recommended Peter gates".
That approval filled the contract values in APPROVED_CONTRACT below:
Peter-only lift authority, rehearsal mode first refusing codes zero,
and enforce only after a clean rehearsal and board proof. The same
approval record says approval alone lifts nothing, so the approval
words are not lift words. Exact lift words from Peter are still owed
and stay unfilled here. No flag, record, or environment value in this
slice can fill them or allow a job.

- Disabled is the default. A body wired to it before a lift refuses the
  shipping job, codes zero. Disabled never means pass through, and no
  environment value can enable it.
- Rehearsal runs the landed halt gate checker and reports whether it
  would allow or refuse, then refuses shipping anyway, codes zero, with
  no side effects. Rehearsal is first, before any enforce path, and it
  proves the checker contract without lifting anything.
- Enforce is not an allow path here. Asking for it, or any unknown
  mode, refuses and names what is still missing: a clean rehearsal,
  board proof, and exact lift words from Peter.

Application, when those prerequisites exist, is a separate step: place
render_body_prefix(job) first in each shipping body, add this module to
the gate modules manifest so sync carries it, and prove one rehearsal
body refusing with codes zero before any lift record exists.
"""
import argparse
import os
import shlex
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from halt_gate import JOB_ACTIONS, HaltRefusal, require_job_allowed  # noqa: E402

# The checker contract Peter approved on 29 Dec 2026. Exact lift words
# stay None on purpose: his approval words lifted nothing, and only
# Peter can give the lift words, in exact form, when he chooses to lift.
APPROVED_CONTRACT = {
    "approved_by": "Peter Archibong",
    "approved_at_wat": "2026-12-29 10:44 Africa/Lagos",
    "approval_words": "Approve all recommended Peter gates",
    "checker_contract": "approved",
    "lift_authority": "Peter only",
    "exact_lift_words_required": True,
    "exact_lift_words": None,
    "rehearsal_first": True,
    "enforce_requires": ("clean rehearsal", "board proof",
                         "exact lift words from Peter"),
}
# What an enforce path still needs, named in every enforce refusal.
ENFORCE_PREREQUISITES = APPROVED_CONTRACT["enforce_requires"]
MODES = ("disabled", "rehearsal")


class HaltBodyRefusal(Exception):
    """Raised with a named reason whenever the guard refuses a job."""


def _refuse(reason):
    """Raise HaltBodyRefusal with the codes zero marker every refusal carries."""
    raise HaltBodyRefusal(f"{reason} codes=0")


def guard(job, mode="disabled", record_path=None, now=None, env=None):
    """Refuse this shipping job, reporting the checker verdict in rehearsal.

    Inputs: literal job id; mode, disabled by default or rehearsal;
    optional lift record path, aware now, and environment mapping passed
    to the checker in rehearsal. Output: none, this never returns. Every
    path raises HaltBodyRefusal with a named reason and codes zero, so a
    body wired before a lift stops before it can ship anything. Nothing
    here books, sends, writes, lifts, or enables anything.
    """
    if not isinstance(job, str) or job not in JOB_ACTIONS:
        _refuse(f"unknown job {job!r}; halt body refuses")
    if mode == "disabled":
        _refuse("halt body application is disabled by default; rehearsal "
                "first, enforce only after "
                + ", ".join(ENFORCE_PREREQUISITES) + ";")
    if mode != "rehearsal":
        _refuse(f"mode {mode!r} is not an allow path; enforce only after "
                + ", ".join(ENFORCE_PREREQUISITES) + ";")
    try:
        require_job_allowed(job, record_path=record_path, now=now, env=env)
    except HaltRefusal as exc:
        _refuse(f"rehearsal: checker would refuse job {job!r}: {exc}; "
                "shipping refused anyway")
    _refuse(f"rehearsal: checker would allow job {job!r}; "
            "shipping refused anyway, no lift in rehearsal")


def render_body_prefix(job):
    """Return the exact first step a later approved application would add.

    Inputs: literal job id from the checker table. Output: body text that
    runs this guard first, in rehearsal mode, and stops the job on its
    refusal. The command names this module by its own shell-quoted
    absolute path, so it works from any working directory and from a
    path containing spaces; render it from the live synced
    copy at application time so the path is the live one. Failure
    behaviour: an unknown job raises HaltBodyRefusal, so a prefix can
    never be rendered for a job the checker does not know. This renders
    text only; it applies it to no body.
    """
    if not isinstance(job, str) or job not in JOB_ACTIONS:
        _refuse(f"unknown job {job!r}; no halt body prefix rendered")
    # Shell-quote the path so a live synced copy under a directory with
    # spaces or shell characters still renders one runnable command.
    script = shlex.quote(os.path.abspath(__file__))
    return (
        "Halt guard, first step, before anything else: run "
        f"`python3 {script} --job {job} --mode rehearsal`. "
        "It refuses with codes=0 in rehearsal, before any lift. "
        "On that refusal, stop this job at once and report the "
        "HALT_BODY line. Do not continue past it."
    )


def main(argv=None):
    """CLI entry: print one HALT_BODY line, always exit 2 refuse, codes zero."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", required=True, help="literal job id")
    parser.add_argument("--mode", default="disabled",
                        help="disabled (default) or rehearsal")
    parser.add_argument("--record", default=None,
                        help="lift scope record path, rehearsal only")
    args = parser.parse_args(argv)
    try:
        guard(args.job, mode=args.mode, record_path=args.record)
    except HaltBodyRefusal as exc:
        print(f"HALT_BODY: REFUSE job={args.job!r} reason={exc}")
        return 2
    # guard never returns; reaching here would be a defect, so refuse.
    print(f"HALT_BODY: REFUSE job={args.job!r} reason=guard returned codes=0")
    return 2


if __name__ == "__main__":
    sys.exit(main())
