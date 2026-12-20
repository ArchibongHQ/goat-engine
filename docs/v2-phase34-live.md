# GOAT v2 blend, verifier, front desk, examiner: live

Live by owner order 20 Dec 2026: nothing shadow. The blend
live arm is consumed in the decision, the verifier withholds on
hard failure with zero codes, the front desk answers only
allowlisted user ids, and the examiner is manual on GitHub hosted runners because hosted
minutes are exhausted, while the local exact-head gate is the
merge examiner of record. Stages stay separate in the log: built is not merged,
merged is not live, live is not proven on a board.

What is built on this branch:

- Blend in files/v2_blend_live.py: live arm is adaptive by
  source strength when present, else live 20/80,
  logged 35/65, fair price, adaptive by source strength, beta
  correction fitted walk-forward on past dates only. Scoring is
  paired Brier, log-loss and closing line value. Promotion guard
  needs 300 decided paired rows, 30 scored days, Brier and
  log-loss beating live and fair price, closing coverage at
  least 90 percent, closing line value not worse, a passed
  rollback drill and owner approval. Other arms are logged
  and scored as measurement only; they change no pick.
- Independent verifier in files/v2_verifier.py: stdlib only,
  re-derives chance and value from frozen inputs, exact card to
  slip parity, manifest hash check, drift fence at 25 percent,
  kickoff cutoff strict at more than 600 seconds, so exactly
  600 is refused and 601 is bookable. Hard failure means
  withheld and zero codes.
- Front desk core in files/v2_front_desk.py: Telegram first,
  allowlist by user id, reader and admin roles, unknown users
  refused with no detail, confirm bound to user and arguments
  for 60 seconds and single use, rate limits persisted, offset
  persisted and advanced only after success or dead letter,
  idempotent update ids, WAT dates, codes load only.
- Examiner in .github/workflows/v2-examiner.yml: GitHub hosted
  runner only, contents read permission, checkout credentials
  not persisted, actions pinned by commit, exact head and base
  printed, fork pull requests get no secrets, missing test
  artifact fails the job by name.
- Rejected grep in scripts/rejected_grep.py with the
  pattern list from the proof drills. Allowlist entries cover
  one exact line hash with a reason and expiry. Expired entries
  count as hits.

Named blockers, by design: promotion of a different arm to live,
deletion of any legacy selector, retention pruning, token
steps in chat, stakes, and code minting outside the verifier
pass. Each needs its proof bar and owner word first. The bot
token itself lives only in the secure runtime; switch-on is
one polling consumer with the old poller disabled in the same
window. No permission letters are needed for this code.

The three live cores are staged into every run folder and are
classified in the consumption ledger. The existing one-engine
20/80 blend and goal verifier remain the board paths until a
separate caller change proves the v2 cores on a fresh board.
The existing Telegram poller remains the only polling consumer
until switch-on disables it in the same window as the front
desk consumer starts. Those are named blockers, not shadow
deployment.
